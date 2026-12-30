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
flags=()
if [[ ${1:-} == --desktop ]]; then
    flags=(-y)
fi
if command -v apt-get >/dev/null; then
    arch=$(dpkg --print-architecture)
    [[ $arch == amd64 || $arch == arm64 ]] || exit 1
    echo "deb [arch=$arch signed-by=$key] $base/apt/$channel/$arch ./" > "$dir/bootstrap.list"
    opts=(-o "Dir::Etc::sourcelist=$dir/bootstrap.list" -o DPkg::Lock::Timeout=180)
    # The desktop package already pulled system dependencies from the distribution.
    apt-get "${opts[@]}" -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=false update --error-on=any
    if [[ ${1:-} == --desktop ]]; then opts+=(-o Dir::Etc::sourceparts=-); fi
    apt-get "${opts[@]}" "${flags[@]}" --no-remove install ferelix-server
elif command -v dnf >/dev/null; then
    case $(uname -m) in x86_64|aarch64) ;; *) exit 1 ;; esac
    if [[ ${1:-} == --desktop ]]; then flags+=(--repo=ferelix-bootstrap); fi
    dnf "${flags[@]}" --refresh --repofrompath="ferelix-bootstrap,$base/rpm/$channel/\$basearch/" \
        --setopt=ferelix-bootstrap.gpgcheck=1 --setopt=ferelix-bootstrap.repo_gpgcheck=1 \
        --setopt="ferelix-bootstrap.gpgkey=file://$key" install ferelix-server
else
    echo "APT or DNF required" >&2
    exit 1
fi

# A promoted binary still contains its original preview repository file.
# Only adjust a fresh install (existing repositories are rejected above).
if [[ $channel == stable ]]; then
    if command -v apt-get >/dev/null; then
        source_file=/etc/apt/sources.list.d/ferelix.sources
        sed -i 's|^URIs: https://repo\.ferelix\.app/apt/preview/|URIs: https://repo.ferelix.app/apt/stable/|' "$source_file"
        grep -Fq 'URIs: https://repo.ferelix.app/apt/stable/' "$source_file"
    else
        source_file=/etc/yum.repos.d/ferelix.repo
        sed -i -e 's|^baseurl=https://repo\.ferelix\.app/rpm/preview/|baseurl=https://repo.ferelix.app/rpm/stable/|' \
            -e 's/^name=Ferelix Server (preview)$/name=Ferelix Server (stable)/' "$source_file"
        grep -Fq 'baseurl=https://repo.ferelix.app/rpm/stable/' "$source_file"
    fi
fi
