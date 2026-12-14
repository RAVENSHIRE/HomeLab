#!/usr/bin/env bash
# Mount MANSCAVE on the Proxmox host at /mnt/manscave (permanently, via /etc/fstab).
# The LXCs get this folder as a bind mount, so only the host talks to the NAS.
#
# Usage (as root on the Proxmox host):
#   ./mount-manscave.sh nfs 192.168.1.20:/volume1/media
#   ./mount-manscave.sh smb //192.168.1.20/media <smb-user>
set -euo pipefail

MOUNTPOINT=/mnt/manscave
# Unprivileged LXCs map container uid/gid 1000 ("media" user) to 101000 on the host.
CT_UID=101000
CT_GID=101000

usage() { sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }

[[ $EUID -eq 0 ]] || { echo "Run as root on the Proxmox host." >&2; exit 1; }
[[ $# -ge 2 ]] || usage
TYPE=$1
SOURCE=$2

if grep -qs "[[:space:]]${MOUNTPOINT}[[:space:]]" /etc/fstab; then
    echo "$MOUNTPOINT is already in /etc/fstab:" >&2
    grep "[[:space:]]${MOUNTPOINT}[[:space:]]" /etc/fstab >&2
    exit 1
fi

case $TYPE in
    nfs)
        apt-get install -y nfs-common
        LINE="$SOURCE $MOUNTPOINT nfs defaults,_netdev,nofail 0 0"
        ;;
    smb|cifs)
        [[ $# -ge 3 ]] || usage
        SMB_USER=$3
        apt-get install -y cifs-utils
        CRED_FILE=/root/.smb-manscave
        read -r -s -p "SMB password for $SMB_USER: " SMB_PASS
        echo
        (umask 077 && printf 'username=%s\npassword=%s\n' "$SMB_USER" "$SMB_PASS" > "$CRED_FILE")
        LINE="$SOURCE $MOUNTPOINT cifs credentials=$CRED_FILE,uid=$CT_UID,gid=$CT_GID,file_mode=0664,dir_mode=0775,iocharset=utf8,_netdev,nofail 0 0"
        ;;
    *)
        usage
        ;;
esac

mkdir -p "$MOUNTPOINT"
cp /etc/fstab "/etc/fstab.bak.$(date +%Y%m%d-%H%M%S)"
echo "$LINE" >> /etc/fstab
systemctl daemon-reload
mount "$MOUNTPOINT"

mkdir -p "$MOUNTPOINT/media/Movies" "$MOUNTPOINT/media/Videos" \
    || echo "Note: could not create media/Movies and media/Videos (NAS permissions). Create them on the NAS." >&2
df -h "$MOUNTPOINT"
echo "MANSCAVE is mounted at $MOUNTPOINT."
