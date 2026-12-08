#!/bin/bash
# collect-cfg.sh - collect the configuration of this host for the diploma Git repository.
#
# Run as root on rocky-srv or rocky-cl:
#     /usr/local/sbin/collect-cfg.sh
# Result: /home/admin1/<hostname>-configs.tar.gz with files at their real paths
# (etc/..., var/..., usr/...) plus _state/*.txt with the current state of services.
#
# Safety: private keys, password databases and Gitea secrets are NEVER collected.
# Every collected file is also checked for "PRIVATE KEY" blocks before packing.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run as root" >&2
    exit 1
fi

HOST=$(hostname -s)
OUT="/home/admin1/${HOST}-configs.tar.gz"
STAGE=$(mktemp -d /root/cfg-XXXXXX)
trap 'rm -rf "$STAGE"' EXIT

# ---------------------------------------------------------------- common
COMMON=(
    /etc/sysctl.d/90-hardening.conf
    /etc/audit/rules.d/diploma.rules
    /etc/modprobe.d/cramfs.conf
    /etc/modprobe.d/freevxfs.conf
    /etc/modprobe.d/hfs.conf
    /etc/modprobe.d/hfsplus.conf
    /etc/modprobe.d/jffs2.conf
    /etc/modprobe.d/usb-storage.conf
    /etc/systemd/coredump.conf.d
    /etc/systemd/journald.conf.d
    /etc/ssh/sshd_config
    /etc/ssh/sshd_config.d
    /etc/sudoers.d/90-hardening
    /etc/security/pwquality.conf.d
    /etc/security/faillock.conf
    /etc/security/pwhistory.conf
    /etc/authselect/authselect.conf
    /etc/pam.d/su
    /etc/profile.d/tmout.sh
    /etc/login.defs
    /etc/fstab
    /etc/issue
    /etc/issue.net
    /etc/selinux/config
    /etc/chrony.conf
    /etc/rsyslog.conf
    /etc/rsyslog.d
    /etc/firewalld/zones
    /etc/cron.d
    /etc/cron.allow
    /etc/at.allow
    /etc/systemd/system/node_exporter.service
)

# ---------------------------------------------------------------- server only
SERVER=(
    /etc/named.conf
    /var/named/corp.local.zone
    /var/named/20.0.10.rev
    /var/named/10.0.10.rev
    /etc/dhcp/dhcpd.conf
    /etc/nginx/nginx.conf
    /etc/nginx/conf.d
    /etc/vsftpd/vsftpd.conf
    /etc/vsftpd/user_list
    /etc/samba/smb.conf
    /etc/exports.d
    /etc/nfs.conf.d
    /etc/squid/squid.conf
    /etc/squid/blocked.txt
    /etc/logrotate.d/remote
    /etc/prometheus/prometheus.yml
    /etc/systemd/system/prometheus.service
    /etc/systemd/system/gitea.service
    /etc/aide.conf
    /etc/pki/diploma-ca/ca.crt
    /etc/pki/diploma-ca/web.cnf
    /etc/pki/tls/certs/rocky-srv.crt
    /usr/local/sbin
)

# ---------------------------------------------------------------- client only
CLIENT=(
    /home/admin1/.ssh/config
)

case "$HOST" in
    rocky-srv) LIST=("${COMMON[@]}" "${SERVER[@]}") ;;
    rocky-cl)  LIST=("${COMMON[@]}" "${CLIENT[@]}") ;;
    *)         LIST=("${COMMON[@]}") ;;
esac

missing=0
for p in "${LIST[@]}"; do
    if [[ -e "$p" ]]; then
        cp -a --parents "$p" "$STAGE/"
    else
        echo "skip (not found): $p"
        missing=$((missing + 1))
    fi
done

# Gitea config: copy with secrets replaced
if [[ -f /etc/gitea/app.ini ]]; then
    mkdir -p "$STAGE/etc/gitea"
    sed -E 's/^(SECRET_KEY|INTERNAL_TOKEN|JWT_SECRET|LFS_JWT_SECRET)[[:space:]]*=.*/\1 = <REDACTED>/' \
        /etc/gitea/app.ini > "$STAGE/etc/gitea/app.ini.redacted"
fi

# ---------------------------------------------------------------- safety net
# 1) never keep key files or password databases, whatever the list says
find "$STAGE" -type f \( -name '*.key' -o -name '*.pem' -o -name 'id_*' ! -name '*.pub' \
    -o -name '*_ed25519' -o -name 'shadow*' -o -name 'gshadow*' -o -name '*.tdb' \) -print -delete \
    | sed 's/^/removed (secret file): /' || true
# 2) never keep files that contain a private key block
{ grep -rlE 'BEGIN ([A-Z]+ )?PRIVATE KEY' "$STAGE" 2>/dev/null || true; } | while read -r f; do
    echo "removed (contains private key): ${f#$STAGE/}"
    rm -f "$f"
done

# ---------------------------------------------------------------- state snapshot
mkdir -p "$STAGE/_state"
set +e   # state snapshot is informational: never abort here
{
    echo "# $HOST state, $(date '+%Y-%m-%d %H:%M %Z')"
    echo; echo "## OS";        cat /etc/rocky-release 2>/dev/null; uname -r
    echo; echo "## SELinux";   sestatus
    echo; echo "## Addresses"; ip -br addr; ip route
} > "$STAGE/_state/system.txt"
firewall-cmd --list-all-zones > "$STAGE/_state/firewalld.txt" 2>&1 || true
ss -tlnup > "$STAGE/_state/listening-ports.txt" 2>&1 || true
systemctl list-unit-files --state=enabled --no-pager > "$STAGE/_state/enabled-services.txt" 2>&1 || true
rpm -qa --qf '%{NAME}-%{VERSION}-%{RELEASE}\n' | sort > "$STAGE/_state/packages.txt"
set -e

tar -czf "$OUT" -C "$STAGE" .
chown admin1: "$OUT"
chmod 600 "$OUT"

echo
echo "Done: $OUT ($(du -h "$OUT" | cut -f1), $(tar -tzf "$OUT" | grep -vc '/$') files, $missing paths not found)"
