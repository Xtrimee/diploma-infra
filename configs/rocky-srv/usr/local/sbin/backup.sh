#!/bin/bash
set -uo pipefail
DEST=/var/backups/daily
FILE="$DEST/backup_$(date +%F_%H%M).tar.gz"
tar --acls --selinux --xattrs -czf "$FILE" /etc /srv /home /root
rc=$?
if [ $rc -le 1 ]; then
  sha256sum "$FILE" > "$FILE.sha256"
  find "$DEST" -type f -mtime +7 -delete
  logger -t backup "OK: $FILE ($(du -h "$FILE" | cut -f1))"
else
  logger -t backup "FAILED rc=$rc"
  exit $rc
fi
