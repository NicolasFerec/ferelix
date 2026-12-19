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
test -f ../clients/web/dist/index.html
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
    download ffmpeg.tar.xz 77e4b5d044ab73e1f26c9aadaa5d6014d1782500bf2c29afb3ab81f5bea98b1f \
        https://github.com/jellyfin/jellyfin-ffmpeg/releases/download/v7.1.4-3/jellyfin-ffmpeg_7.1.4-3_portable_linuxarm64-gpl.tar.xz
else
    download nfpm.tar.gz 494554fc9105c0bcea5c5e8e6cb9b4ac155ff5b22f27501c9e9e8d8803ca1c15 \
        https://github.com/goreleaser/nfpm/releases/download/v2.49.2/nfpm_2.49.2_Linux_x86_64.tar.gz
    download ffmpeg.tar.xz cab9ff40a47e4232d231e4eb7e4e85fabfeec56c6905266bc94291fc0881f83f \
        https://github.com/jellyfin/jellyfin-ffmpeg/releases/download/v7.1.4-3/jellyfin-ffmpeg_7.1.4-3_portable_linux64-gpl.tar.xz
fi
tar -C cache -xf cache/nfpm.tar.gz nfpm
rm -rf dist
mkdir -p dist/{bin,server}
tar -C dist/bin -xf cache/ffmpeg.tar.xz ffmpeg ffprobe
python=$(uv python find --managed-python "$(cat ../.python-version)")
cp -a "$(dirname "$(dirname "$python")")" dist/python
rm -rf dist/python/{include,share,lib/python*/site-packages}
find dist/python/bin -type f ! -name "python3.[0-9][0-9]" -delete
find dist/python/bin -xtype l -delete
dist/python/bin/python3 -I -B -c 'import sqlite3; assert sqlite3.sqlite_version_info >= (3,55,0)'
uv export --directory ../server --locked --no-default-groups --no-emit-project --quiet >cache/requirements.txt
uv pip install --target dist/packages --python "$python" --no-build --require-hashes --link-mode copy -r cache/requirements.txt
rm -rf dist/packages/bin
git -C .. archive HEAD:server app alembic alembic.ini LICENSE | tar -C dist/server -xf -
cp launch.py dist/server/
install -m 755 open-ferelix dist/bin/
cp -r ../clients/web/dist dist/server/app/static
cp ../clients/web/LICENSE dist/server/app/static/GPL-3.0.txt
cp ../server/LICENSE dist/server/app/static/AGPL-3.0.txt
printf 'FERELIX_REVISION=%s\nFERELIX_REF=refs/tags/server/v%s\n' "$(git rev-parse HEAD)" "$1" >dist/version
find dist -type d -name __pycache__ -prune -exec rm -rf {} +
chmod -R a+rX dist
channel=stable
if [[ $1 == *-* ]]; then channel=preview; fi
for file in ferelix.sources ferelix.repo; do
    sed -e 's/${CHANNEL}/'"$channel"'/g' -e 's/${PACKAGE_ARCH}/'"$PACKAGE_ARCH"'/g' "repository/$file" > "cache/$file"
done
for type in deb rpm; do
    cache/nfpm package --config nfpm.yml --packager "$type" --target "out/ferelix-server-${1}-$arch.$type"
done
(cd out && sha256sum "ferelix-server-$1-$arch."{deb,rpm} >"ferelix-server-$1-linux-$arch.sha256")
