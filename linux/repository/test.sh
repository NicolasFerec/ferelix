#!/usr/bin/env bash
# Check the deployed routes without downloading the packages.
set -euo pipefail
base=${1:-https://repo.ferelix.app}
releases=https://github.com/NicolasFerec/ferelix/releases
version=0.1.0-alpha.2
check() {
    local actual
    actual=$(curl -sS --max-time 15 -o /dev/null -w '%{http_code} %{redirect_url}' "$base$1")
    if [[ "$actual" != "$2 ${3:-}" ]]; then
        echo "Unexpected response for $1: $actual" >&2
        exit 1
    fi
}
# Only the redirect target is needed before a release. None of these assets need to exist yet.
for channel in stable preview; do
    v=1.2.3
    if [[ $channel == preview ]]; then v=1.2.3-rc.4; fi
    for arch in x86_64 aarch64; do
        debarch=amd64
        if [[ $arch == aarch64 ]]; then debarch=arm64; fi
        for name in ferelix-desktop ferelix-desktop-host; do
            file=$name-$v-$arch
            check "/apt/desktop/$channel/$debarch/$file.deb" 302 "$releases/download/desktop/v$v/$file.deb"
            check "/rpm/desktop/$channel/$arch/$file.rpm" 302 "$releases/download/desktop/v$v/$file.rpm"
        done
    done
done
if [[ ${2:-} == desktop ]]; then exit 0; fi
check /health 200
check / 302 "$releases"
for arch in arm64 x86_64; do
    for suffix in "$arch.deb" "$arch.rpm" "linux-$arch.sha256"; do
        file=ferelix-server-$version-$suffix
        check "/packages/$file" 302 "$releases/download/server/v$version/$file"
    done
done
check /packages/unknown.deb 404
check /packages/ferelix-server-0.1.0-alpha.2-x86_64.exe 404
check /Caddyfile 404
for path in apt/preview/amd64/InRelease rpm/stable/aarch64/repodata/repomd.xml keys/ferelix.asc; do
    check "/$path" 302 "https://raw.githubusercontent.com/NicolasFerec/ferelix/linux-repository/$path"
done
for path in apt/preview/amd64 rpm/stable/aarch64; do
    if [[ $path == apt/* ]]; then
        v=1.2.3-rc.4 suffix=x86_64.deb
    else
        v=1.2.3 suffix=arm64.rpm
    fi
    file=ferelix-server-$v-$suffix
    check "/$path/$file" 302 "$releases/download/server/v$v/$file"
    for component in runtime ffmpeg; do
        file=ferelix-$component-1797687913-$suffix
        check "/$path/$file" 302 "$releases/download/linux/v1797687913/$file"
    done
done
