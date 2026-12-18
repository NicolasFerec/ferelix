#!/bin/sh
set -eu
if [ -d /run/systemd/system ] && systemctl is-active --quiet ferelix.service; then
    if ! /opt/ferelix/python/bin/python3 -I -S -B -c '
import socket, sys
with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(8)
    s.connect("/run/ferelix/upgrade.sock")
    sys.exit(s.recv(1) != b"1")
'; then
        echo "Ferelix is busy or unavailable. Retry the upgrade after playback ends." >&2
        exit 1
    fi
    touch /run/ferelix-resume
    systemctl stop ferelix.service
fi
