"""Launch analysis children at low priority without changing the API or playback encoders."""

import asyncio
import logging
import os
import subprocess
from importlib import import_module
from typing import Any

logger = logging.getLogger(__name__)
_windows = os.name == "nt"


def _lower_priority(pid: int) -> None:
    if not _windows:
        return
    psutil = import_module("psutil")
    try:
        child = psutil.Process(pid)
    except psutil.Error:
        return  # A short probe may have already exited.
    for setter, priority in ((child.nice, psutil.BELOW_NORMAL_PRIORITY_CLASS), (child.ionice, psutil.IOPRIO_VERYLOW)):
        try:
            setter(priority)
        except psutil.Error, OSError:
            # Restricted accounts can be denied one priority class but allowed the other.
            logger.debug("Cannot lower analysis priority for PID %s", pid, exc_info=True)


async def spawn(*args: str, **kwargs: Any) -> asyncio.subprocess.Process:
    proc = await asyncio.create_subprocess_exec(*args, **kwargs)
    _lower_priority(proc.pid)
    return proc


def popen(args: list[str], **kwargs: Any) -> subprocess.Popen:
    proc = subprocess.Popen(args, **kwargs)
    _lower_priority(proc.pid)
    return proc


def run(
    args: list[str],
    *,
    timeout: float,
    check: bool = False,
    capture_output: bool = False,
    input: bytes | None = None,
    **kwargs: Any,
) -> subprocess.CompletedProcess:
    if not _windows:
        return subprocess.run(args, timeout=timeout, check=check, capture_output=capture_output, input=input, **kwargs)
    # subprocess.run doesn't expose the PID until it is too late to set I/O priority.
    if capture_output:
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE
    with popen(args, **kwargs) as proc:
        try:
            stdout, stderr = proc.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            exc.stdout, exc.stderr = proc.communicate()
            raise
        except BaseException:
            proc.kill()
            raise
        result = subprocess.CompletedProcess(args, proc.returncode, stdout, stderr)
        if check:
            result.check_returncode()
        return result


def check_output(args: list[str], **kwargs: Any) -> bytes:
    return run(args, stdout=subprocess.PIPE, check=True, **kwargs).stdout
