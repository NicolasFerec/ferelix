#!/bin/sh
set -eu
# PackageKit still owns the transaction lock. Queue the second transaction.
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload
    systemctl --no-block start ferelix-desktop-installer.service
fi
