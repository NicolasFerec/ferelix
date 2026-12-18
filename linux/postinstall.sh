#!/bin/sh
set -eu
if ! getent passwd ferelix >/dev/null; then
    useradd --system --user-group --home-dir /var/lib/ferelix --no-create-home --shell /bin/false ferelix
fi
for group in render video; do
    if getent group "$group" >/dev/null; then usermod -aG "$group" ferelix; fi
done
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload
    if [ -f /run/ferelix-resume ]; then
        systemctl start ferelix.service
        rm -f /run/ferelix-resume
    elif [ "$1" = 1 ] || { [ "$1" = configure ] && [ -z "${2:-}" ]; }; then
        systemctl enable --now ferelix.service
    fi
fi
