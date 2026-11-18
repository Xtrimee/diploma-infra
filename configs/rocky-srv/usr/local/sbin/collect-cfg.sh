#!/bin/bash
OUT=/root/cfg
rm -rf $OUT; mkdir -p $OUT/cisco
FILES="
/etc/ssh/sshd_config.d/10-diploma.conf
/etc/security/pwquality.conf.d/10-diploma.conf
/etc/security/faillock.conf
/etc/chrony.conf
/etc/rsyslog.d/10-remote.conf
/etc/logrotate.d/remote
/etc/nginx/conf.d/10-hardening.conf
/etc/named.conf
/var/named/corp.local.zone
/var/named/20.0.10.rev
/etc/dhcp/dhcpd.conf
/etc/vsftpd/vsftpd.conf
/etc/vsftpd/user_list
/etc/exports.d/diploma.exports
/etc/nfs.conf.d/10-diploma.conf
/etc/samba/smb.conf
/etc/squid/squid.conf
/etc/squid/blocked.txt
/etc/prometheus/prometheus.yml
/etc/systemd/system/prometheus.service
/etc/systemd/system/node_exporter.service
/var/named/10.0.10.rev
/usr/local/sbin/backup.sh
/usr/local/sbin/collect-cfg.sh
/usr/local/sbin/wan-on.sh
/usr/local/sbin/wan-off.sh
/etc/cron.d/backup
"
for f in $FILES; do
  [ -f "$f" ] && cp --parents "$f" $OUT/
done
cp /home/ftpuser/upload/*.cfg $OUT/cisco/ 2>/dev/null
firewall-cmd --list-all-zones > $OUT/firewalld-zones.txt
getenforce > $OUT/selinux.txt
tar -czf /home/admin1/rocky-srv-configs.tar.gz -C /root cfg
chown admin1:admin1 /home/admin1/rocky-srv-configs.tar.gz
