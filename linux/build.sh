#!/usr/bin/env bash
# Run after building clients/web. Never install on the build host.
set -euo pipefail
cd "$(dirname "$0")"
case "$(uname -sm)" in
    "Linux x86_64") arch=x86_64; export PACKAGE_ARCH=amd64 ;;
    "Linux aarch64") arch=arm64; export PACKAGE_ARCH=arm64 ;;
    *) echo "Unsupported platform" >&2; exit 1 ;;
esac
[[ ${1:-} =~ ^[0-9]+\.[0-9]+\.[0-9]+(-(alpha|beta|rc)\.[1-9][0-9]*)?$ ]] || { echo 'Expected a server version, e.g. 0.1.0-alpha.1' >&2; exit 1; }
reuse_server=$(jq -r '(.maintenance or .promotion)' cache/plan.json)
export VERSION="${1/-/\~}"
mkdir -p cache out
download() {
    if ! echo "$2  cache/$1" | sha256sum --check --status; then
        curl -fsSL --retry 3 "$3" -o "cache/$1"
        echo "$2  cache/$1" | sha256sum --check
    fi
}
if [[ $arch == arm64 ]]; then
    download nfpm.tar.gz c8fbda66464c76d0dff238ac6edbca5d818c14b333a10611f7dd9a492b7cefde \
        https://github.com/goreleaser/nfpm/releases/download/v2.49.2/nfpm_2.49.2_Linux_arm64.tar.gz
else
    download nfpm.tar.gz 494554fc9105c0bcea5c5e8e6cb9b4ac155ff5b22f27501c9e9e8d8803ca1c15 \
        https://github.com/goreleaser/nfpm/releases/download/v2.49.2/nfpm_2.49.2_Linux_x86_64.tar.gz
fi
tar -C cache -xf cache/nfpm.tar.gz nfpm
plan() { jq -er "$1" cache/plan.json; }
test "$(plan .server)" = "$1"
export RUNTIME FFMPEG UPSTREAM
RUNTIME=$(plan .runtime.revision)
FFMPEG=$(plan .ffmpeg.revision)
stamp=$(plan .stamp)
rm -rf dist
mkdir -p dist/{bin,server} cache/{baseline,published}
if [[ $FFMPEG == "$stamp" ]]; then
    download ffmpeg.tar.xz "$(plan ".ffmpeg.assets.$arch.sha256")" "$(plan ".ffmpeg.assets.$arch.url")"
    tar -C dist/bin -xf cache/ffmpeg.tar.xz ffmpeg ffprobe
    echo "https://github.com/jellyfin/jellyfin-ffmpeg/tree/v$(plan .ffmpeg.version)" >cache/ffmpeg.txt
    dist/bin/ffmpeg -L >>cache/ffmpeg.txt 2>&1
    dist/bin/ffmpeg -buildconf >>cache/ffmpeg.txt 2>&1
fi
if [[ $RUNTIME == "$stamp" ]]; then
    download python.tar.gz "$(plan ".runtime.assets.$arch.sha256")" "$(plan ".runtime.assets.$arch.url")"
    echo "$(plan .runtime.requirements)  cache/runtime.txt" | sha256sum --check
    tar -C dist -xf cache/python.tar.gz
    rm -rf dist/python/{include,share,lib/python*/site-packages}
    find dist/python/bin -type f ! -name "python3.[0-9][0-9]" -delete
    find dist/python/bin -xtype l -delete
    python=dist/python/bin/python3
    "$python" -I -B -c 'import sqlite3; assert sqlite3.sqlite_version_info >= (3,55,0)'
    uv pip install --target dist/packages --python "$python" --no-build --require-hashes --link-mode copy -r cache/runtime.txt
    rm -rf dist/packages/bin
fi
if [[ $reuse_server == false ]]; then
    test -f ../clients/web/dist/index.html
    git -C .. archive HEAD:server app alembic alembic.ini LICENSE | tar -C dist/server -xf -
    cp launch.py dist/server/
    cp -r ../clients/web/dist dist/server/app/static
    cp ../clients/web/LICENSE dist/server/app/static/GPL-3.0.txt
    cp ../server/LICENSE dist/server/app/static/AGPL-3.0.txt
    printf 'FERELIX_REVISION=%s\nFERELIX_REF=refs/tags/server/v%s\n' "$(git rev-parse HEAD)" "$1" >dist/version
fi
find dist -type d -name __pycache__ -prune -exec rm -rf {} +
chmod -R a+rX dist
cat preinstall.sh remember-channel.sh > cache/server-preinstall.sh
channel=$(jq -er '.channel | select(. == "preview" or . == "stable")' cache/plan.json)
for file in ferelix.sources ferelix.repo; do
    sed -e 's/${CHANNEL}/'"$channel"'/g' -e 's/${PACKAGE_ARCH}/'"$PACKAGE_ARCH"'/g' "repository/$file" > "cache/$file"
done
# Test each upgrade independently, even on the first release of a channel.
outputs=()
reused=()
for name in runtime ffmpeg server; do
    config=$name.yml
    if [[ $name == server ]]; then
        config=nfpm.yml
        revision=$1
        tag=server/v$1
        reuse=$reuse_server
    else
        revision=$(plan ".$name.revision")
        tag=linux/v$revision
        UPSTREAM=$(plan ".$name.version")
        reuse=false
        if [[ $revision != "$stamp" ]]; then reuse=true; fi
    fi
    for type in deb rpm; do
        pkg="ferelix-$name-$revision-$arch.$type"
        package=(cache/nfpm package --config "$config" --packager "$type" --target)
        if [[ $reuse == true ]]; then
            # Reuse exactly the published files for integration tests only.
            download "published/$pkg" "$(plan ".hashes[\"$pkg\"]")" "https://github.com/NicolasFerec/ferelix/releases/download/$tag/$pkg"
            reused+=("$pkg")
            cp "cache/published/$pkg" "cache/baseline/$name.$type"
            continue
        fi
        if [[ $reuse_server == true ]]; then
            previous=$(plan ".baseline.$name")
            old="ferelix-$name-$previous-$arch.$type"
            download "published/$old" "$(plan ".hashes[\"$old\"]")" "https://github.com/NicolasFerec/ferelix/releases/download/linux/v$previous/$old"
            cp "cache/published/$old" "cache/baseline/$name.$type"
        else
            VERSION=0.0.0~alpha.0 RUNTIME=0 FFMPEG=0 "${package[@]}" "cache/baseline/$name.$type"
        fi
        VERSION=${revision/-/\~} "${package[@]}" "out/$pkg"
        outputs+=("$pkg")
    done
done
if (( ${#outputs[@]} )); then
    (cd out && sha256sum "${outputs[@]}" >"ferelix-server-$1-linux-$arch.sha256")
else
    # Promotion passes only verified hashes and the universal installers to signing.
    (cd cache/published && sha256sum "${reused[@]}") >"out/ferelix-server-$1-linux-$arch.sha256"
fi
