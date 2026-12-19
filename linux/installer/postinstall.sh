#!/bin/sh
set -eu
# PackageKit still holds the transaction lock. Never wait here.
if [ -d /run/systemd/system ] && [ ! -e /opt/ferelix/server/launch.py ]; then
    systemctl daemon-reload
    systemctl --no-block start ferelix-installer.service
fi
