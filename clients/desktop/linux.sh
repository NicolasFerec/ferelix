#!/usr/bin/env bash
# Build independently versioned native host and UI packages.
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
host=$(git log -1 --format=%ct -- src-tauri linux.sh)
test -n "$host"
mkdir -p dist/native
install -m 755 src-tauri/target/release/ferelix-desktop dist/native/ferelix-desktop
cat >dist/ferelix.desktop <<DESKTOP
[Desktop Entry]
Type=Application
Name=Ferelix Desktop
Exec=/opt/ferelix-desktop/ferelix-desktop
Icon=ferelix-desktop
Categories=AudioVideo;Player;
Terminal=false
DESKTOP
for format in deb rpm; do
 case "$format" in
   deb) remove="/usr/bin/dpkg --remove" ;;
   rpm) remove="/usr/bin/rpm -e" ;;
 esac
 sed "s|@REMOVE@|$remove|" linux/uninstall >dist/uninstall
 for part in host ui; do
  name=ferelix-desktop-$part
  case $part in
    host) src=dist/native; dest=/opt/ferelix-desktop; revision=$host ;;
    ui) src=ui; dest=/opt/ferelix-desktop/ui; revision=${VERSION/-/\~}; name=ferelix-desktop ;;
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
  - src: dist/uninstall
    dst: /usr/libexec/ferelix-desktop/uninstall
    file_info:
      mode: 0755
  - src: linux/io.github.nicolasferec.FerelixDesktopUninstall.desktop
    dst: /usr/share/applications/io.github.nicolasferec.FerelixDesktopUninstall.desktop
  - src: linux/io.github.nicolasferec.FerelixDesktop.metainfo.xml
    dst: /usr/share/metainfo/io.github.nicolasferec.FerelixDesktop.metainfo.xml
overrides:
  deb:
    depends: ["ferelix-desktop-host (>= $host)", bash, zenity, "pkexec | policykit-1"]
  rpm:
    depends: ["ferelix-desktop-host >= $host", bash, zenity, polkit]
CONFIG
  else
    cat >>dist/package.yml <<CONFIG
overrides:
  deb:
    depends: [libmpv2, libwebkit2gtk-4.1-0, libgtk-3-0, ca-certificates, xdg-utils]
  rpm:
    depends: [mpv-libs, webkit2gtk4.1, gtk3, ca-certificates, xdg-utils]
CONFIG
  fi
  dist/nfpm package --config dist/package.yml --packager "$format" --target "dist/$name-$VERSION-$arch.$format"
 done
done

if [[ $arch == x86_64 ]]; then bash linux/installer/build.sh; fi
