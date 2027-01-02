import os
import sys
import traceback
from pathlib import Path

_dlls = os.add_dll_directory(
    str(Path(sys.executable).parent / "packages/pywin32_system32")
)
from . import system as host


def main():
    action, *args = sys.argv[1:] or ["open"]
    if action == "service":
        from .service import run

        return run()
    if action == "update":
        from .updates import check

        return check()
    if action == "apply":
        from .install import apply

        return apply(int(args[0]), args[1] == "1", args[2:] == ["1"])
    if action in ("startup-auto", "startup-demand"):
        from .install import run

        run("sc", "config", host.NAME, "start=", action.removeprefix("startup-"))
        return 0
    if action == "uninstall":
        from .install import remove

        return remove()
    if action in ("backup", "restore"):
        import subprocess

        return subprocess.call(host.server_args(action), cwd=host.BUNDLE / "server")
    if action in ("drain", "cancel"):
        return int(host.request(action) != "idle" and action == "drain")
    if action in ("start", "stop", "stop-idle"):
        if action == "stop-idle" and host.request("drain") != "idle":
            return 2
        host.change_service(action == "start")
        return 0
    if action in ("login", "relaunch", "open"):
        from .tray import run

        return run(action)
    raise ValueError(action)


try:
    sys.exit(main())
except Exception:  # noqa: BLE001 - pythonw has no console for uncaught exceptions
    if sys.stderr:
        traceback.print_exc()
    else:
        import win32api

        win32api.OutputDebugString(traceback.format_exc())
        if sys.argv[1:2] in (["apply"], ["uninstall"]):
            with (host.ROOT / "host-error.log").open("a", encoding="utf-8") as log:
                traceback.print_exc(file=log)
        if len(sys.argv) == 1:
            win32api.MessageBox(0, str(sys.exception()), host.NAME, 16)
    sys.exit(1)
