"""Handle the pre-Python tray's bare 'Active relaunch' in its own session."""

import os
import sys

if sys.orig_argv[1:] == ["relaunch"]:
    # Never allow Python to interpret 'relaunch' as a script in the caller's cwd.
    try:
        import subprocess

        subprocess.Popen([sys.executable, "-I", "-B", "-m", "ferelix_host", "relaunch"])
    except Exception:  # noqa: BLE001 - prevent fallback to a local script on any failure
        os._exit(1)
    os._exit(0)
