"""Transactional service installation and rollback across versioned directories."""

import json
import socket
import subprocess
import sys
import time
import winreg
from contextlib import contextmanager
from pathlib import Path

import win32api
import win32file
import win32service

from . import system as host

TASK = "Ferelix Updates"
DISCOVERY_RULES = (("mDNS", "UDP", 5353), ("Discovery", "UDP", 45821))


def run(tool, *args, required=True):
    subprocess.run(
        [host.SYSTEM / (tool + ".exe"), *args],
        check=required,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def service_command(exe):
    return subprocess.list2cmdline(host.command(exe, "service"))


def clear_firewall():
    for suffix in ("HTTP", *(rule[0] for rule in DISCOVERY_RULES)):
        run(
            "netsh",
            "advfirewall",
            "firewall",
            "delete",
            "rule",
            "name=Ferelix " + suffix,
            required=False,
        )


def register_startup_tasks():
    # Grant the service only read/execute on these two fixed operations, never
    # SERVICE_CHANGE_CONFIG (which could also replace the executable).
    import win32security
    from win32com.client import Dispatch

    sid = win32security.LookupAccountName(None, r"NT SERVICE\Ferelix")[0]
    account = win32security.ConvertSidToStringSid(sid)
    acl = f"D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGX;;;{account})"
    scheduler = Dispatch("Schedule.Service")
    scheduler.Connect()
    folder = scheduler.GetFolder("\\")
    for mode in ("auto", "demand"):
        task = scheduler.NewTask(0)
        task.Settings.DisallowStartIfOnBatteries = False
        task.Settings.StopIfGoingOnBatteries = False
        task.Settings.ExecutionTimeLimit = "PT1M"
        action = task.Actions.Create(0)  # TASK_ACTION_EXEC
        action.Path = str(host.SYSTEM / "sc.exe")
        action.Arguments = f"config Ferelix start= {mode}"
        # TASK_CREATE_OR_UPDATE, TASK_LOGON_SERVICE_ACCOUNT
        folder.RegisterTaskDefinition(f"Ferelix {mode}", task, 6, "SYSTEM", None, 5, acl)


def configure(exe):
    # Preserve the existing start mode on updates and rollback.
    run("sc", "config", host.NAME, "binPath=", service_command(exe))
    clear_firewall()
    if host.read("Lan", 1):
        python = Path(exe).parent.parent / "python/python.exe"
        for name, protocol, port in [
            *DISCOVERY_RULES,
            ("HTTP", "TCP", host.read("Port", 8659)),
        ]:
            run(
                "netsh",
                "advfirewall",
                "firewall",
                "add",
                "rule",
                "name=Ferelix " + name,
                "dir=in",
                "action=allow",
                "protocol=" + protocol,
                f"localport={port}",
                "profile=private",
                "remoteip=LocalSubnet",
                f"program={python}",
            )


def start():
    host.change_service(True)
    for _ in range(45):
        if host.state() == win32service.SERVICE_STOPPED:
            break
        try:
            if int(host.request()) >= 0:
                return
        except (win32api.error, TimeoutError):
            pass
        time.sleep(1)
    raise RuntimeError("Server startup failed")


def activate(exe):
    run(
        "schtasks",
        "/Create",
        "/TN",
        TASK,
        "/SC",
        "MINUTE",
        "/MO",
        "1",
        "/TR",
        subprocess.list2cmdline(host.command(exe, "update")),
        "/RU",
        "SYSTEM",
        "/F",
    )
    host.write("Active", str(exe))
    host.write(host.NAME, subprocess.list2cmdline(host.command(exe, "login")), host.RUN)
    host.write("Rollback", "")


@contextmanager
def lock():
    handle = win32file.CreateFile(
        str(host.ROOT / "install.lock"),
        0xC0000000,
        0,
        None,
        win32file.OPEN_ALWAYS,
        0,
        None,
    )
    try:
        yield
    finally:
        handle.Close()


def restore(old):
    host.change_service(False)
    host.write("Port", old["Port"])
    host.write("Lan", int(old["Lan"]))
    if old["Backup"]:
        subprocess.run(host.command(old["Exe"], "restore"), check=True)
    configure(old["Exe"])
    start()
    activate(old["Exe"])


def recover():
    if not host.read("Rollback"):
        return False
    with lock():
        if pending := host.read("Rollback"):
            restore(json.loads(pending))
            return True
    return False


def apply(port, lan, preview=False):
    if not 1024 <= port <= 65535:
        return 1
    with lock():
        if host.read("Rollback"):
            raise RuntimeError("Recovery pending")
        previous = host.read("Active")
        if previous and Path(previous).name.lower() != "pythonw.exe":
            # Only a legacy tray invokes pythonw without -m. Enable the isolated
            # sitecustomize hook for this migration, leaving the cached block intact.
            config = host.CURRENT.with_name(
                f"python{sys.version_info.major}{sys.version_info.minor}._pth"
            )
            if "import site" not in config.read_text().splitlines():
                with config.open("a", encoding="ascii") as paths:
                    paths.write("\nimport site\n")
        # Keep the existing rollback journal readable by the previous task.
        old = {
            "Exe": previous,
            "Port": host.read("Port", 8659),
            "Lan": bool(host.read("Lan", 1)),
            "Backup": False,
        }
        if host.state() is None:
            with socket.socket() as test:
                test.bind(("", port))
            run(
                "sc",
                "create",
                host.NAME,
                "binPath=",
                service_command(host.CURRENT),
                "start=",
                "auto",
                "obj=",
                r"NT SERVICE\Ferelix",
                "DisplayName=",
                "Ferelix Server",
            )
        else:
            if not previous:
                raise RuntimeError("Service name in use")
            if (
                host.state() == win32service.SERVICE_RUNNING
                and host.request("drain") != "idle"
            ):
                return 2
            host.change_service(False)
        try:
            if not previous:
                run("sc", "sidtype", host.NAME, "unrestricted")
                run(
                    "sc",
                    "failure",
                    host.NAME,
                    "reset=",
                    "86400",
                    "actions=",
                    "restart/10000/restart/60000",
                )
            run(
                "icacls",
                str(host.DATA),
                "/inheritance:r",
                "/grant:r",
                "*S-1-5-18:(OI)(CI)F",
                "*S-1-5-32-544:(OI)(CI)F",
                r"NT SERVICE\Ferelix:(OI)(CI)M",
            )
            (host.DATA / "logs").mkdir(exist_ok=True)
            if (host.DATA / "database/ferelix.db").exists():
                subprocess.run(
                    host.command(previous or host.CURRENT, "backup"), check=True
                )
                old["Backup"] = True
            if previous:
                host.write("Rollback", json.dumps(old))
            host.write("Port", port)
            host.write("Lan", int(lan))
            # Scope the preference to this protected bundle so rollback restores it too.
            marker = host.BUNDLE / "preview"
            if preview:
                marker.touch()
            else:
                marker.unlink(missing_ok=True)
            register_startup_tasks()
            configure(host.CURRENT)
            start()
            activate(host.CURRENT)
        except Exception:
            if previous:
                restore(old)
            else:
                remove()
                if old["Backup"]:
                    subprocess.run(host.command(host.CURRENT, "restore"), check=True)
            raise
    return 0


def remove():
    if host.state() is not None:
        host.change_service(False)
        run("sc", "delete", host.NAME)
    for task in (TASK, "Ferelix auto", "Ferelix demand"):
        run("schtasks", "/Delete", "/TN", task, "/F", required=False)
    clear_firewall()
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, host.RUN, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, host.NAME)
    except FileNotFoundError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, host.KEY)
    except FileNotFoundError:
        pass
