#!/bin/sh
set -eu
if [ -d /run/systemd/system ] && { [ "$1" = remove ] || [ "$1" = 0 ]; }; then
    systemctl disable --now ferelix.service
fi
