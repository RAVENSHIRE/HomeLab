#!/usr/bin/env bash
# Create two unprivileged Debian 13 LXCs on the Proxmox host and set them up:
#   media-agent  (Claude + TMDB + yt-dlp)   and   jellyfin  (media server)
# Both get MANSCAVE (/mnt/manscave on the host) as a bind mount.
#
# Usage (as root on the Proxmox host, after mount-manscave.sh):
#   ./create-lxcs.sh [--agent-id 210] [--jellyfin-id 211] [--storage local-lvm]
#                    [--bridge vmbr0] [--template-storage local]
set -euo pipefail

AGENT_ID=210
JELLYFIN_ID=211
STORAGE=local-lvm
BRIDGE=vmbr0
TEMPLATE_STORAGE=local
MOUNTPOINT=/mnt/manscave

while [[ $# -gt 0 ]]; do
    case $1 in
        --agent-id) AGENT_ID=$2; shift 2 ;;
        --jellyfin-id) JELLYFIN_ID=$2; shift 2 ;;
        --storage) STORAGE=$2; shift 2 ;;
        --bridge) BRIDGE=$2; shift 2 ;;
        --template-storage) TEMPLATE_STORAGE=$2; shift 2 ;;
        *) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
    esac
done

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source-path=SCRIPTDIR source=lib.sh
source "$SCRIPT_DIR/lib.sh"

if [[ $EUID -ne 0 ]] || ! command -v pct >/dev/null; then
    echo "Run as root on the Proxmox host." >&2
    exit 1
fi
mountpoint -q "$MOUNTPOINT" || { echo "MANSCAVE is not mounted at $MOUNTPOINT. Run mount-manscave.sh first." >&2; exit 1; }
for id in "$AGENT_ID" "$JELLYFIN_ID"; do
    if pct status "$id" >/dev/null 2>&1; then
        echo "Container $id already exists. Pick other IDs with --agent-id / --jellyfin-id." >&2
        exit 1
    fi
done

echo "==> Debian 13 template"
pveam update >/dev/null
TEMPLATE=$(pveam available --section system | awk '{print $2}' \
    | grep -E '^debian-13-standard_.*_amd64\.tar\.zst$' | sort -V | tail -n1 || true)
[[ -n $TEMPLATE ]] || { echo "No debian-13-standard template found (pveam available)." >&2; exit 1; }
if ! pveam list "$TEMPLATE_STORAGE" | grep -qF "$TEMPLATE"; then
    pveam download "$TEMPLATE_STORAGE" "$TEMPLATE"
fi

create_ct() {
    local id=$1 name=$2 cores=$3 memory=$4 disk=$5
    echo "==> Creating CT $id ($name)"
    pct create "$id" "$TEMPLATE_STORAGE:vztmpl/$TEMPLATE" \
        --hostname "$name" --cores "$cores" --memory "$memory" --swap 512 \
        --rootfs "$STORAGE:$disk" \
        --net0 "name=eth0,bridge=$BRIDGE,ip=dhcp" \
        --unprivileged 1 --features nesting=1 --onboot 1 \
        --mp0 "$MOUNTPOINT,mp=$MOUNTPOINT"
    pct start "$id"
    wait_for_network "$id"
}

create_ct "$AGENT_ID" media-agent 2 2048 8
create_ct "$JELLYFIN_ID" jellyfin 4 4096 16

echo "==> Installing media-agent in CT $AGENT_ID"
deploy_agent "$AGENT_ID"

echo "==> Installing Jellyfin in CT $JELLYFIN_ID"
pct push "$JELLYFIN_ID" "$SCRIPT_DIR/../lxc/setup-jellyfin.sh" /root/setup-jellyfin.sh
pct exec "$JELLYFIN_ID" -- bash /root/setup-jellyfin.sh

AGENT_IP=$(pct exec "$AGENT_ID" -- hostname -I | awk '{print $1}')
JELLYFIN_IP=$(pct exec "$JELLYFIN_ID" -- hostname -I | awk '{print $1}')
cat <<MSG

Done.
  Jellyfin:     http://$JELLYFIN_IP:8096   (finish the setup wizard, see README)
  media-agent:  CT $AGENT_ID ($AGENT_IP)
Next: put your keys into /etc/media-agent.env inside CT $AGENT_ID:
  pct enter $AGENT_ID
  nano /etc/media-agent.env
  su - media -c media-agent
MSG
