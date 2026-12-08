#!/bin/bash
# Offsite copy of local backups to Rocky-CL (runs after backup.sh)
set -euo pipefail
trap 'logger -t backup "OFFSITE FAILED"' ERR
rsync -a -e "ssh -i /root/.ssh/backup_ed25519 -p 2222 -o BatchMode=yes" /var/backups/daily/ bkrecv@rocky-cl.corp.local:rocky-srv/
logger -t backup "OFFSITE OK: copied to rocky-cl"
