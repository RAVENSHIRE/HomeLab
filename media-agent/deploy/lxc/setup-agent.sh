#!/usr/bin/env bash
# Install media-agent inside its LXC (Debian 13). Run as root. Safe to run again (updates).
set -euo pipefail

APP_DIR=/opt/media-agent
APP_USER=media
APP_UID=1000   # maps to 101000 on the Proxmox host (see mount-manscave.sh)
ENV_FILE=/etc/media-agent.env

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends python3 python3-venv ffmpeg ca-certificates

if ! id "$APP_USER" >/dev/null 2>&1; then
    if getent passwd "$APP_UID" >/dev/null; then
        echo "uid $APP_UID is taken; creating $APP_USER with another uid (check MANSCAVE write access)." >&2
        useradd --create-home --shell /bin/bash "$APP_USER"
    else
        useradd --create-home --uid "$APP_UID" --shell /bin/bash "$APP_USER"
    fi
fi

# Virtualenv with the agent, yt-dlp and the deno JavaScript runtime yt-dlp needs for YouTube.
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/.venv/bin/pip" install --quiet --upgrade "$APP_DIR"
ln -sf "$APP_DIR/.venv/bin/media-agent" /usr/local/bin/media-agent

if [[ ! -f $ENV_FILE ]]; then
    install -m 640 -o root -g "$APP_USER" "$APP_DIR/.env.example" "$ENV_FILE"
    echo "Created $ENV_FILE - fill in ANTHROPIC_API_KEY and TMDB_READ_TOKEN."
fi
install -d -o "$APP_USER" -g "$APP_USER" /var/tmp/media-agent

if [[ -d /mnt/manscave/media/Movies ]]; then
    if su "$APP_USER" -c 'test -w /mnt/manscave/media/Movies'; then
        echo "MANSCAVE Movies folder is writable for $APP_USER."
    else
        echo "WARNING: $APP_USER cannot write to /mnt/manscave/media/Movies (see README: permissions)." >&2
    fi
else
    echo "WARNING: /mnt/manscave/media/Movies not found. Is MANSCAVE mounted on the host?" >&2
fi

"$APP_DIR/.venv/bin/media-agent" --help >/dev/null && echo "media-agent installed: run 'su - media -c media-agent'"
