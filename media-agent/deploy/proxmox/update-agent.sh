#!/usr/bin/env bash
# Copy the current media-agent code into its LXC and reinstall it. Keeps /etc/media-agent.env.
# Usage (as root on the Proxmox host): ./update-agent.sh [agent-ct-id, default 210]
set -euo pipefail
AGENT_ID=${1:-210}
SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source-path=SCRIPTDIR source=lib.sh
source "$SCRIPT_DIR/lib.sh"
if [[ $EUID -ne 0 ]] || ! command -v pct >/dev/null; then
    echo "Run as root on the Proxmox host." >&2
    exit 1
fi
deploy_agent "$AGENT_ID"
echo "media-agent in CT $AGENT_ID updated."
