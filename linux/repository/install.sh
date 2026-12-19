#!/usr/bin/env bash
# Release template. The signing job embeds the channel and pinned public key.
set -euo pipefail
channel=@CHANNEL@
base=https://repo.ferelix.app
[[ $EUID == 0 ]] || { echo "Run this installer with sudo bash" >&2; exit 1; }
if [[ -f /etc/apt/sources.list.d/ferelix.sources || -f /etc/yum.repos.d/ferelix.repo ]]; then
    echo "Ferelix repository already configured. Use the system package manager to upgrade." >&2
    exit 1
fi
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
chmod 755 "$dir"
key=$dir/ferelix.asc
cat >"$key" <<'KEY'
@KEY@
KEY
chmod 644 "$key"
if command -v apt-get >/dev/null; then
    arch=$(dpkg --print-architecture)
    [[ $arch == amd64 || $arch == arm64 ]] || exit 1
    echo "deb [arch=$arch signed-by=$key] $base/apt/$channel/$arch ./" > "$dir/bootstrap.list"
    opts=(-o "Dir::Etc::sourcelist=$dir/bootstrap.list")
    apt-get "${opts[@]}" update --error-on=any
    apt-get "${opts[@]}" install ferelix-server
elif command -v dnf >/dev/null; then
    dnf --refresh --repofrompath="ferelix-bootstrap,$base/rpm/$channel/\$basearch/" \
        --setopt=ferelix-bootstrap.gpgcheck=1 --setopt=ferelix-bootstrap.repo_gpgcheck=1 \
        --setopt="ferelix-bootstrap.gpgkey=file://$key" install ferelix-server
else
    echo "APT or DNF required" >&2
    exit 1
fi
