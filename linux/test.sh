#!/usr/bin/env bash
# Run against the generated baseline and candidate, never against a host service.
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
desktop=false
if ! jq -e .maintenance cache/plan.json >/dev/null; then desktop=true; fi
podman build -t "$image" --build-arg DESKTOP="$desktop" --build-arg BASE="docker.io/library/$base" -f test.Dockerfile cache/empty
id=$(podman run -d --systemd always "$image")
inside() { podman exec "$id" "$@"; }
trap 'podman rm -f "$id" >/dev/null' EXIT
trap 'inside journalctl -u ferelix -u ferelix-installer -n 50 --no-pager || true' ERR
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
if [[ $desktop == true ]]; then
    # Keep the actual post-install hook and systemd transaction. Only replace
    # the network and public key with a disposable signed repository.
    fixture=$(mktemp -d)
    bash installer/test-repository.sh "$1" "$fixture"
    podman cp "$fixture" "$id:/srv/installer-test"
    rm -rf "$fixture"
    inside sh -ec 'mkdir -p /etc/systemd/system/ferelix-installer.service.d
        printf "%s\n" "[Service]" "ExecStart=" "ExecStart=/srv/installer-test/install --desktop" \
          > /etc/systemd/system/ferelix-installer.service.d/test.conf'
    podman cp cache/installer/ferelix-installer-*."$1" "$id:/tmp/setup.$1"
    inside "${install[@]}" "/tmp/setup.$1"
    inside cat /usr/libexec/ferelix-installer/install | cmp - cache/installer/install
    inside test -x /usr/libexec/ferelix-installer/status
    inside timeout 180 sh -ec 'while systemctl show -p ActiveState --value ferelix-installer | grep -q activating; do sleep 1; done
        systemctl is-active --quiet ferelix'
    podman cp installer/test-ui.sh "$id:/tmp/"
    inside bash /tmp/test-ui.sh
    inside "${remove[@]}" ferelix-installer
    inside test ! -e /usr/libexec/ferelix-installer/install
else
    for name in server runtime ffmpeg; do
        podman cp "cache/baseline/$name.$1" "$id:/tmp/$name.$1"
    done
    inside "${install[@]}" "/tmp/server.$1" "/tmp/runtime.$1" "/tmp/ffmpeg.$1"
fi
check
# Exercise an existing preview subscription upgrading to the shared stable build.
preview_upgrade=false
if jq -e 'has("preview_previous")' cache/plan.json >/dev/null; then
    preview_upgrade=true
    if [[ $1 == deb ]]; then
        inside sed -i 's|/apt/stable/|/apt/preview/|' /etc/apt/sources.list.d/ferelix.sources
    else
        inside sed -i 's|/rpm/stable/|/rpm/preview/|' /etc/yum.repos.d/ferelix.repo
    fi
fi
inside sh -c 'echo "# keep me" >> /etc/ferelix.conf'
play start
for name in runtime ffmpeg server; do
    revision=$2
    if [[ $name != server ]]; then revision=$(jq -er ".$name.revision" cache/plan.json); fi
    candidate="out/ferelix-$name-$revision-$arch.$1"
    if [[ $name == server ]]; then
        if jq -e '(.maintenance or .promotion)' cache/plan.json >/dev/null; then continue; fi
    elif [[ $revision != "$(jq -er .stamp cache/plan.json)" ]]; then
        continue
    fi
    podman cp "$candidate" "$id:/tmp/new.$1"
    if inside "${install[@]}" "/tmp/new.$1" >"cache/${base/:/-}-busy.log" 2>&1; then
        echo "Upgrade of $name during playback was not rejected" >&2
        exit 1
    fi
    grep 'Retry the upgrade' "cache/${base/:/-}-busy.log"
    play continue
    play end
    # A signed-in, idle browser must not prevent an upgrade.
    if [[ $name == server ]]; then
        podman exec -d "$id" /opt/ferelix/python/bin/python3 -I -B /tmp/test-playback.py activity
        inside timeout 12 sh -c 'until test -f /tmp/activity-connected; do sleep 0.1; done'
    fi
    inside "${install[@]}" "/tmp/new.$1"
    check
    play verify
    play start-again
done
if ! jq -e '(.maintenance or .promotion)' cache/plan.json >/dev/null; then
    play startup
    play continue
fi
play end
inside grep 'keep me' /etc/ferelix.conf
channel=$(jq -er '.channel | select(. == "preview" or . == "stable")' cache/plan.json)
# Maintenance tests install the original server package directly, bypassing setup.
if [[ $desktop == false ]]; then channel=$(jq -er .server_channel cache/plan.json); fi
if [[ $preview_upgrade == true ]]; then channel=preview; fi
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
