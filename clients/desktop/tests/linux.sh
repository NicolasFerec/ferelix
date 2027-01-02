#!/usr/bin/env bash
# Inspect the actual UI packages. Never prompt for privileges or remove packages.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/bin"
cat >"$work/bin/zenity" <<'STUB'
#!/bin/bash
echo "$*" >>"$LOG/dialogs"
[[ $1 != --question || ${CANCEL:-} != yes ]]
STUB
cat >"$work/bin/pkexec" <<'STUB'
#!/bin/bash
echo "$*" >>"$LOG/request"
exit "${RESULT:-0}"
STUB
chmod +x "$work/bin/"*
export PATH="$work/bin:$PATH" LOG="$work"
for file in "$1"/ferelix-desktop-[0-9]*.{deb,rpm}; do
    root=$(mktemp -d "$work/pkg.XXXXXX")
    case "$file" in
        *.deb) dpkg-deb -x "$file" "$root"; command='/usr/bin/dpkg --remove' ;;
        *.rpm) rpm2cpio "$file" | (cd "$root" && cpio -idm --quiet); command='/usr/bin/rpm -e' ;;
    esac
    share=$root/usr/share
    meta=$share/metainfo/io.github.nicolasferec.FerelixDesktop.metainfo.xml
    desktop=$share/applications/ferelix-desktop.desktop
    shortcut=$share/applications/io.github.nicolasferec.FerelixDesktopUninstall.desktop
    script=$root/usr/libexec/ferelix-desktop/uninstall
    desktop-file-validate "$desktop" "$shortcut"
    grep -Fxq "Name=Uninstall Ferelix Desktop" "$shortcut"
    appstreamcli validate --no-net "$meta"
    grep -Fq '<pkgname>ferelix-desktop</pkgname>' "$meta"
    grep -Fq '<launchable type="desktop-id">ferelix-desktop.desktop</launchable>' "$meta"
    grep -Fxq 'Exec=/usr/libexec/ferelix-desktop/uninstall' "$shortcut"
    test -s "$share/icons/hicolor/scalable/apps/ferelix-desktop.svg"
    test -x "$script"
    : >"$LOG/request"
    : >"$LOG/dialogs"
    CANCEL=yes "$script"
    test ! -s "$LOG/request"
    grep -q -- '--default-cancel' "$LOG/dialogs"
    RESULT=126 "$script"
    if grep -Eq '^--(info|error)' "$LOG/dialogs"; then exit 1; fi
    if RESULT=1 "$script"; then exit 1; fi
    grep -q '^--error' "$LOG/dialogs"
    env -u LC_ALL LANG=C.UTF-8 LC_MESSAGES=fr_FR.UTF-8 "$script"
    grep -q '^--info .*Désinstaller Ferelix Desktop' "$LOG/dialogs"
    # Check every privileged request, including the two simulated failures.
    printf '%s ferelix-desktop ferelix-desktop-host\n' "$command" "$command" "$command" | cmp - "$LOG/request"
done

# Exercise the bootstrap from the same release, with no system package changes.
cat >"$work/bin/systemctl" <<'STUB'
#!/bin/bash
case $1 in
    show) echo "${STATE:-dead}" ;;
    --no-block) echo "$*" >"$LOG/retry"; exit 1 ;;
esac
STUB
cat >"$work/bin/zenity" <<'STUB'
#!/bin/bash
echo "$*" >>"$LOG/dialogs"
if [[ $1 == --progress ]]; then cat >"$LOG/progress"; fi
[[ $1 != "${CANCEL:-}" ]]
STUB
printf '%s\n' '#!/bin/sh' 'echo "$@" >>"$LOG/install"' >"$work/bin/apt-get"
cp "$work/bin/apt-get" "$work/bin/dnf"
printf '%s\n' '#!/bin/sh' 'echo arm64' >"$work/bin/dpkg"
printf '%s\n' '#!/bin/sh' 'echo aarch64' >"$work/bin/uname"
chmod +x "$work/bin/"*
export XDG_RUNTIME_DIR="$work" LC_ALL=C
for file in "$1"/ferelix-desktop-installer-preview.{deb,rpm}; do
    root=$(mktemp -d "$work/bootstrap.XXXXXX")
    case "$file" in
        *.deb)
            dpkg-deb -x "$file" "$root"
            cmp linux/repository/ferelix.asc "$root/usr/share/keyrings/ferelix-desktop.asc"
            grep -Fq 'https://repo.ferelix.app/apt/desktop/preview/$(ARCH) ./' "$root/etc/apt/sources.list.d/ferelix-desktop.list"
            ;;
        *.rpm)
            rpm2cpio "$file" | (cd "$root" && cpio -idm --quiet)
            cmp linux/repository/ferelix.asc "$root/etc/pki/rpm-gpg/RPM-GPG-KEY-ferelix-desktop"
            repo="$root/etc/yum.repos.d/ferelix-desktop.repo"
            grep -Fxq 'baseurl=https://repo.ferelix.app/rpm/desktop/preview/$basearch/' "$repo"
            grep -Fxq 'repo_gpgcheck=1' "$repo"
            grep -Fxq 'gpgcheck=1' "$repo"
            ;;
    esac
    desktop-file-validate "$root"/usr/share/applications/*.desktop
    appstreamcli validate --no-net "$root"/usr/share/metainfo/*.xml
    dir=$root/usr/libexec/ferelix-desktop-installer
    test -x "$dir/show-progress"
    test -x "$dir/install"
    test -x "$dir/status"
    player=$root/opt/ferelix-desktop
    mkdir -p "$player/ui"
    echo test >"$player/ui/index.html"
    printf '%s\n' '#!/bin/sh' 'touch "$LOG/opened"' >"$player/ferelix-desktop"
    chmod +x "$player/ferelix-desktop"
    sed "s|/opt/ferelix-desktop|$player|g" "$dir/install" >"$work/install-test"
    sed "s|/opt/ferelix-desktop|$player|g" "$dir/status" >"$work/status-test"
    : >"$LOG/install"
    bash "$work/install-test"
    grep -q ' install ferelix-desktop$' "$LOG/install"
    if grep -q 'ferelix-server' "$LOG/install"; then exit 1; fi
    rm -f "$LOG/opened" "$LOG/retry"
    CANCEL=--progress bash "$work/status-test"
    CANCEL=--question bash "$work/status-test"
    test ! -f "$LOG/opened"
    if STATE=failed bash "$work/status-test"; then exit 1; fi
    grep -Fxq -- '--no-block start ferelix-desktop-installer.service' "$LOG/retry"
    test ! -f "$LOG/opened"
    bash "$work/status-test"
    test -f "$LOG/opened"
done
