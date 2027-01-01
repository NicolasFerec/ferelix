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

# The same server package can be served by both channels. Register the
# requested source on first install (existing repositories are rejected above).
if command -v apt-get >/dev/null; then
    source_file=/etc/apt/sources.list.d/ferelix.sources
    sed -Ei "s|^(URIs: https://repo[.]ferelix[.]app/apt/)[a-z]+/|\1$channel/|" "$source_file"
    grep -Fq "URIs: https://repo.ferelix.app/apt/$channel/" "$source_file"
else
    source_file=/etc/yum.repos.d/ferelix.repo
    sed -Ei -e "s|^(baseurl=https://repo[.]ferelix[.]app/rpm/)[a-z]+/|\1$channel/|" \
        -e "s/^name=Ferelix Server .*/name=Ferelix Server ($channel)/" "$source_file"
    grep -Fq "baseurl=https://repo.ferelix.app/rpm/$channel/" "$source_file"
fi
