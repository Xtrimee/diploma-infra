#!/usr/bin/env python3
"""
cisco_tool.py - automation for the Cisco part of the diploma lab (PNETLab).

Connects to node consoles through PNETLab telnet ports (Netmiko, cisco_ios_telnet).

  python cisco_tool.py backup                 # save running-config of every node to configs/cisco/*.cfg
  python cisco_tool.py baseline               # base hardening: users, SSH v2, NTP, syslog, banner, write mem
  python cisco_tool.py stp                    # rapid-PVST, root primary/secondary, portfast + bpduguard
  python cisco_tool.py backup --only MLS1,SW1

Passwords are asked interactively (getpass) and are NEVER stored in the repository.
Backups are redacted: secrets/passwords in saved files are replaced with <REDACTED>.
"""
import argparse
import getpass
import re
import sys
from datetime import datetime
from pathlib import Path

from netmiko import ConnectHandler

PNET_HOST = "192.168.178.128"

# name -> console telnet port in PNETLab, role, management interface, access ports (for portfast)
DEVICES = {
    "R1":   {"port": 30002, "role": "router", "mgmt_if": None,    "access_ports": []},
    "MLS1": {"port": 30004, "role": "mls",    "mgmt_if": "Vlan99", "access_ports": []},
    "MLS2": {"port": 30005, "role": "mls",    "mgmt_if": "Vlan99", "access_ports": []},
    "SW1":  {"port": 30006, "role": "switch", "mgmt_if": "Vlan99",
             "access_ports": ["Gi0/1", "Gi0/2", "Gi0/3", "Gi1/0"]},
    "SW2":  {"port": 30007, "role": "switch", "mgmt_if": "Vlan99",
             "access_ports": ["Gi0/1", "Gi0/2", "Gi0/3"]},
}

NTP_SERVER = "10.0.20.10"
SYSLOG_SERVER = "10.0.20.10"
DOMAIN = "corp.local"
TIMEZONE = ("AZT", 4)
BANNER = "Authorized access only. Activity is monitored and logged."

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKUP_DIR = REPO_ROOT / "configs" / "cisco"

SECRET_PATTERNS = [
    (re.compile(r"^(\s*username \S+ .*?(?:secret|password) \d+) \S+", re.M), r"\1 <REDACTED>"),
    (re.compile(r"^(\s*enable (?:secret|password)(?: level \d+)? \d+) \S+", re.M), r"\1 <REDACTED>"),
    (re.compile(r"^(\s*ip ftp password(?: \d+)?) \S+", re.M), r"\1 <REDACTED>"),
    (re.compile(r"^(\s*(?:snmp-server community) )\S+", re.M), r"\1<REDACTED>"),
    (re.compile(r"^(\s*(?:key-string|password|authentication-key \d+ md5)(?: \d+)?) \S+", re.M), r"\1 <REDACTED>"),
    # IPsec / IKE pre-shared keys (crypto ikev2 keyring, crypto isakmp key)
    (re.compile(r"^(\s*pre-shared-key(?: (?:local|remote))?(?: \d+)?) \S+", re.M), r"\1 <REDACTED>"),
    (re.compile(r"^(\s*crypto isakmp key(?: \d+)?) \S+", re.M), r"\1 <REDACTED>"),
]


def redact(text: str) -> str:
    for pattern, repl in SECRET_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def connect(name: str, enable_secret: str):
    dev = DEVICES[name]
    params = {
        "device_type": "cisco_ios_telnet",
        "host": PNET_HOST,
        "port": dev["port"],
        "username": "",
        "password": "",
        "secret": enable_secret,
        "global_delay_factor": 2,
        "conn_timeout": 30,
        "timeout": 120,
        "fast_cli": False,
    }
    conn = ConnectHandler(**params)
    conn.enable()
    return conn


def select_devices(only: str | None):
    if not only:
        return list(DEVICES)
    names = [n.strip().upper() for n in only.split(",") if n.strip()]
    bad = [n for n in names if n not in DEVICES]
    if bad:
        sys.exit(f"Unknown device(s): {', '.join(bad)}. Known: {', '.join(DEVICES)}")
    return names


def run_for_each(names, action, enable_secret):
    results = {}
    for name in names:
        print(f"[{name}] connecting to {PNET_HOST}:{DEVICES[name]['port']} ...")
        try:
            conn = connect(name, enable_secret)
            try:
                action(name, conn)
                results[name] = "OK"
            finally:
                conn.disconnect()
        except Exception as exc:  # keep going with other nodes
            results[name] = f"FAILED: {exc.__class__.__name__}: {exc}"
            print(f"[{name}] {results[name]}")
    print("\n=== Summary ===")
    for name, status in results.items():
        print(f"{name:5} {status}")
    return all(v == "OK" for v in results.values())


# ---------------------------------------------------------------- backup
def do_backup(name, conn):
    config = conn.send_command("show running-config", read_timeout=120)
    version = conn.send_command("show version | include Cisco IOS|uptime")
    header = f"! Backup of {name} taken {datetime.now():%Y-%m-%d %H:%M:%S} via console {PNET_HOST}:{DEVICES[name]['port']}\n"
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    path = BACKUP_DIR / f"{name}.cfg"
    path.write_text(header + redact(config) + "\n", encoding="utf-8")
    print(f"[{name}] saved {path} ({len(config.splitlines())} lines)")


# -------------------------------------------------------------- baseline
def make_baseline(name, user, user_pw, enable_pw):
    dev = DEVICES[name]
    cmds = [
        "service timestamps debug datetime msec localtime",
        "service timestamps log datetime msec localtime",
        "service password-encryption",
        "no ip http server",
        "no ip http secure-server",
        "no ip domain lookup",
        f"ip domain name {DOMAIN}",
        f"banner motd ^C {BANNER} ^C",
        f"clock timezone {TIMEZONE[0]} {TIMEZONE[1]}",
        f"username {user} privilege 15 secret {user_pw}",
        f"enable secret {enable_pw}",
        "ip ssh version 2",
        "ip ssh time-out 60",
        "ip ssh authentication-retries 3",
        "line con 0",
        " exec-timeout 10 0",
        " logging synchronous",
        "line vty 0 4",
        " transport input ssh",
        " login local",
        " exec-timeout 10 0",
        "exit",
    ]
    if dev["role"] in ("switch", "mls"):
        # firewall is the gateway: no L3 on the switches, they only need a default gateway
        cmds += ["no ip routing", "ip default-gateway 10.0.1.1"]
    if dev["mgmt_if"]:  # nodes in the management VLAN can reach NTP/syslog through the firewall
        cmds += [
            f"ntp server {NTP_SERVER}",
            f"ntp source {dev['mgmt_if']}",
            f"logging host {SYSLOG_SERVER}",
            "logging trap informational",
            f"logging source-interface {dev['mgmt_if']}",
        ]
    return cmds


def generate_rsa(conn):
    """crypto key generate rsa needs hostname + domain (set before) and may ask a question."""
    conn.config_mode()
    out = conn.send_command_timing("crypto key generate rsa modulus 2048", read_timeout=240)
    if "yes/no" in out.lower():
        out += conn.send_command_timing("no")
    conn.exit_config_mode()
    return out


def do_baseline_factory(user, user_pw, enable_pw):
    def do_baseline(name, conn):
        conn.send_config_set(make_baseline(name, user, user_pw, enable_pw), read_timeout=60)
        generate_rsa(conn)
        conn.send_command_timing("write memory")
        ssh = conn.send_command("show ip ssh | include SSH")
        print(f"[{name}] baseline applied and saved. {ssh.strip()}")
    return do_baseline


# ------------------------------------------------------------------- stp
def do_stp(name, conn):
    dev = DEVICES[name]
    if dev["role"] == "router":
        print(f"[{name}] router - skipped")
        return
    cmds = ["spanning-tree mode rapid-pvst", "spanning-tree extend system-id"]
    if name == "MLS1":
        cmds.append("spanning-tree vlan 1,10,20,99 priority 4096")
    elif name == "MLS2":
        cmds.append("spanning-tree vlan 1,10,20,99 priority 8192")
    for port in dev["access_ports"]:
        cmds += [f"interface {port}", " spanning-tree portfast", " spanning-tree bpduguard enable"]
    conn.send_config_set(cmds, read_timeout=60)
    conn.send_command_timing("write memory")
    summary = conn.send_command("show spanning-tree summary | include mode|Root")
    print(f"[{name}] STP configured and saved.\n{summary}")


# ------------------------------------------------------------------ main
def main():
    parser = argparse.ArgumentParser(description="Cisco lab automation over PNETLab consoles")
    parser.add_argument("action", choices=["backup", "baseline", "stp"])
    parser.add_argument("--only", help="comma separated device names, e.g. MLS1,SW1")
    args = parser.parse_args()
    names = select_devices(args.only)

    enable_secret = getpass.getpass("Current enable secret (Enter if none): ")

    if args.action == "backup":
        ok = run_for_each(names, do_backup, enable_secret)
    elif args.action == "baseline":
        user = input("New local admin username [netadmin]: ").strip() or "netadmin"
        user_pw = getpass.getpass(f"Password for {user}: ")
        user_pw2 = getpass.getpass("Repeat password: ")
        new_enable = getpass.getpass("NEW enable secret: ")
        if user_pw != user_pw2 or not user_pw or not new_enable:
            sys.exit("Passwords empty or do not match - nothing was changed.")
        ok = run_for_each(names, do_baseline_factory(user, user_pw, new_enable), enable_secret)
    else:
        ok = run_for_each(names, do_stp, enable_secret)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
