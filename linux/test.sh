#!/usr/bin/env bash
# Run with two increasing package versions, never against a host service.
set -euo pipefail
cd "$(dirname "$0")"
arch=$(uname -m)
if [[ $arch == aarch64 ]]; then arch=arm64; fi
case "$1" in
    deb) base=${DEB_BASE:-debian:trixie-slim}; install=(apt-get -y install); remove=(apt-get -y remove);;
    rpm) base=fedora:43; install=(dnf -y '--disablerepo=*' install); remove=(dnf -y '--disablerepo=*' remove --no-autoremove);;
    *) exit 2;;
esac
image=localhost/ferelix-test-${base/:/-}
mkdir -p cache/empty
podman build -t "$image" --build-arg BASE="docker.io/library/$base" -f test.Dockerfile cache/empty
id=$(podman run -d --systemd always "$image")
inside() { podman exec "$id" "$@"; }
trap 'podman rm -f "$id" >/dev/null' EXIT
trap 'inside journalctl -u ferelix -n 25 --no-pager || true' ERR
check() {
    inside /opt/ferelix/python/bin/python3 -ISB /tmp/test-desktop.py
    inside systemctl is-enabled ferelix
    inside curl -fsS --retry 30 --retry-connrefused --retry-delay 1 http://127.0.0.1:8659/health
    inside curl -fsS http://127.0.0.1:8659/ | grep -q 'id="app"'
}
play() { inside /opt/ferelix/python/bin/python3 -I -B /tmp/test-playback.py "$1"; }
# Wait for boot-time /tmp cleanup before staging test files.
inside systemctl is-system-running --wait || inside test -d /run/systemd/system
podman cp test-desktop.py "$id:/tmp/"
podman cp test-playback.py "$id:/tmp/"
podman cp "out/ferelix-server-$2-$arch.$1" "$id:/tmp/first.$1"
podman cp "out/ferelix-server-$3-$arch.$1" "$id:/tmp/second.$1"
inside "${install[@]}" "/tmp/first.$1"
check
inside sh -c 'echo "# keep me" >> /etc/ferelix.conf'
play start
if inside "${install[@]}" "/tmp/second.$1" >"cache/${base/:/-}-busy.log" 2>&1; then
    echo 'Upgrade during playback was not rejected' >&2
    exit 1
fi
grep 'Retry the upgrade' "cache/${base/:/-}-busy.log"
play continue
play end
# A signed-in, idle browser must not prevent an upgrade.
podman exec -d "$id" /opt/ferelix/python/bin/python3 -I -B /tmp/test-playback.py activity
inside timeout 12 sh -c 'until test -f /tmp/activity-connected; do sleep 0.1; done'
inside "${install[@]}" "/tmp/second.$1"
check
inside grep 'keep me' /etc/ferelix.conf
channel=stable
if [[ $3 == *-* ]]; then channel=preview; fi
if [[ $1 == deb ]]; then
    source_path=/etc/apt/sources.list.d/ferelix.sources
    key_path=/usr/share/keyrings/ferelix.asc
    inside grep -Fx "URIs: https://repo.ferelix.app/apt/$channel/${arch/x86_64/amd64}/" "$source_path"
    inside grep -Fx "Signed-By: $key_path" "$source_path"
else
    source_path=/etc/yum.repos.d/ferelix.repo
    key_path=/etc/pki/rpm-gpg/RPM-GPG-KEY-ferelix
    inside grep -Fx "baseurl=https://repo.ferelix.app/rpm/$channel/\$basearch/" "$source_path"
    inside grep -Fx "gpgkey=file://$key_path" "$source_path"
fi
inside cat "$key_path" | cmp - repository/ferelix.asc
play verify
inside "${remove[@]}" ferelix-server
inside test ! -e "$source_path"
inside test ! -e "$key_path"
inside test -f /var/lib/ferelix/ferelix.db
inside test ! -e /opt/ferelix/server/launch.py
component=io.github.nicolasferec.FerelixServer
inside test ! -e /opt/ferelix/bin/open-ferelix
inside test ! -e "/usr/share/applications/$component.desktop"
inside test ! -e "/usr/share/icons/hicolor/scalable/apps/$component.svg"
inside test ! -e "/usr/share/metainfo/$component.metainfo.xml"
if inside systemctl is-active --quiet ferelix; then exit 1; fi
echo "$1 lifecycle OK"
