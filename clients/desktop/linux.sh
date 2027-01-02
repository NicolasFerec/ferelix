#!/usr/bin/env bash
# Build an independently versioned runtime, native host and UI.
set -euo pipefail
arch=$(uname -m)
case "$arch" in
  x86_64) deb=amd64; digest=494554fc9105c0bcea5c5e8e6cb9b4ac155ff5b22f27501c9e9e8d8803ca1c15 ;;
  aarch64) deb=arm64; digest=c8fbda66464c76d0dff238ac6edbca5d818c14b333a10611f7dd9a492b7cefde ;;
  *) exit 1 ;;
esac
mkdir -p dist
if [[ ! -f dist/nfpm.tar.gz ]]; then
  curl -fsSL --retry 3 "https://github.com/goreleaser/nfpm/releases/download/v2.49.2/nfpm_2.49.2_Linux_${deb/amd64/x86_64}.tar.gz" -o dist/nfpm.tar.gz
fi
echo "$digest  dist/nfpm.tar.gz" | sha256sum -c
tar xf dist/nfpm.tar.gz -C dist nfpm
node package.cjs
engine=$(cat node_modules/electron/dist/version)
host=$(git log -1 --format=%ct -- main.cjs links.cjs mpv.cjs preload.cjs worker.cjs updates.cjs package.cjs package-lock.json linux.sh)
rm -rf dist/runtime
cp -a node_modules/electron/dist dist/runtime
rm -f dist/runtime/resources/default_app.asar
cat >dist/ferelix.desktop <<DESKTOP
[Desktop Entry]
Type=Application
Name=Ferelix Desktop
Exec=/opt/ferelix-desktop/electron --ozone-platform=x11
Icon=ferelix-desktop
Categories=AudioVideo;Player;
Terminal=false
DESKTOP
for format in deb rpm; do
 for part in engine host ui; do
  name=ferelix-desktop-$part
  case $part in
    engine) src=dist/runtime; dest=/opt/ferelix-desktop; revision=$engine ;;
    host) src=dist/app; dest=/opt/ferelix-desktop/resources/app; revision=$host ;;
    ui) src=ui; dest=/opt/ferelix-desktop/resources/app/ui; revision=${VERSION/-/\~}; name=ferelix-desktop ;;
  esac
  cat >dist/package.yml <<CONFIG
name: $name
arch: $deb
platform: linux
version: "$revision"
version_schema: none
release: "1"
description: Ferelix Desktop $part
maintainer: Ferelix <noreply@github.com>
license: AGPL-3.0-only AND MIT
section: video
contents:
  - src: $src/
    dst: $dest
    type: tree
CONFIG
  if [[ $part == ui ]]; then
    cat >>dist/package.yml <<CONFIG
  - src: dist/ferelix.desktop
    dst: /usr/share/applications/ferelix-desktop.desktop
  - src: ui/assets/brand/ferelix-icon.svg
    dst: /usr/share/icons/hicolor/scalable/apps/ferelix-desktop.svg
overrides:
  deb:
    depends: ["ferelix-desktop-host (>= $host)", "ferelix-desktop-engine (>= $engine)", libmpv2, nodejs, libgtk-3-0, libnss3, libasound2, libgbm1, libxss1]
  rpm:
    depends: ["ferelix-desktop-host >= $host", "ferelix-desktop-engine >= $engine", mpv-libs, nodejs, gtk3, nss, alsa-lib, mesa-libgbm, libXScrnSaver]
CONFIG
  fi
  dist/nfpm package --config dist/package.yml --packager "$format" --target "dist/$name-$VERSION-$arch.$format"
 done
done
