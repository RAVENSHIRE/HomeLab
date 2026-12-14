#!/usr/bin/env bash
# Install Jellyfin from the official Jellyfin repository inside a Debian LXC. Run as root.
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends curl gnupg ca-certificates

install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://repo.jellyfin.org/jellyfin_team.gpg.key | gpg --dearmor --yes -o /etc/apt/keyrings/jellyfin.gpg

# shellcheck source=/dev/null
. /etc/os-release
cat > /etc/apt/sources.list.d/jellyfin.sources <<SOURCES
Types: deb
URIs: https://repo.jellyfin.org/${ID}
Suites: ${VERSION_CODENAME}
Components: main
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/jellyfin.gpg
SOURCES

apt-get update
apt-get install -y jellyfin
systemctl enable --now jellyfin

echo "Jellyfin is running: http://$(hostname -I | awk '{print $1}'):8096"
