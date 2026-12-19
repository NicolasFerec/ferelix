#!/bin/sh
set -eu
if [ -d /run/systemd/system ] && [ -f /run/ferelix-resume ]; then
    systemctl start ferelix.service
    rm -f /run/ferelix-resume
fi
