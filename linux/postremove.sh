#!/bin/sh
set -eu
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload
    if [ "$1" = abort-upgrade ] && [ -f /run/ferelix-resume ]; then
        systemctl start ferelix.service
        rm -f /run/ferelix-resume
    fi
fi
