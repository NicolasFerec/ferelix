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
