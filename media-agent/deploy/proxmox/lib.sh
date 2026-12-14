#!/usr/bin/env bash
# Shared helpers for create-lxcs.sh and update-agent.sh (sourced, not run).

PROJECT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)

wait_for_network() {
    local id=$1
    for _ in $(seq 1 30); do
        if pct exec "$id" -- getent hosts deb.debian.org >/dev/null 2>&1; then
            return 0
        fi
        sleep 2
    done
    echo "CT $id has no network/DNS after 60 s. Check bridge and DHCP." >&2
    exit 1
}

# Pack the project (without secrets or caches), copy it into the CT and run setup-agent.sh there.
deploy_agent() {
    local id=$1 archive
    archive=$(mktemp --suffix=.tar.gz)
    tar -C "$PROJECT_DIR" \
        --exclude=.env --exclude=.venv --exclude=__pycache__ --exclude=.pytest_cache --exclude='*.egg-info' --exclude=build \
        -czf "$archive" .
    pct push "$id" "$archive" /root/media-agent.tar.gz
    rm -f "$archive"
    pct exec "$id" -- bash -c 'rm -rf /opt/media-agent.new && mkdir -p /opt/media-agent.new \
        && tar -xzf /root/media-agent.tar.gz -C /opt/media-agent.new && rm /root/media-agent.tar.gz \
        && rm -rf /opt/media-agent && mv /opt/media-agent.new /opt/media-agent'
    pct exec "$id" -- bash /opt/media-agent/deploy/lxc/setup-agent.sh
}
