#!/bin/sh
set -eu
# PackageKit still holds the transaction lock. Never wait here.
[ -d /run/systemd/system ] || exit 0
if [ -e /opt/ferelix/server/launch.py ]; then
    timeout 4 /usr/libexec/ferelix-installer/show-progress || true
else
    systemctl daemon-reload
    systemctl --no-block start ferelix-installer.service
fi
