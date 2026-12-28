import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services import background_process as background


@pytest.fixture
def windows(monkeypatch):
    psutil = SimpleNamespace(
        Process=Mock(), Error=ProcessLookupError, BELOW_NORMAL_PRIORITY_CLASS=16384, IOPRIO_VERYLOW=0
    )
    monkeypatch.setattr(background, "_windows", True)
    monkeypatch.setattr(background, "import_module", lambda _: psutil)
    return psutil


async def test_workers_and_decoders_target_only_child_processes(windows):
    worker = await background.spawn(sys.executable, "-c", "pass")
    assert await worker.wait() == 0
    windows.Process.assert_called_once_with(worker.pid)
    windows.Process.return_value.nice.assert_called_once_with(16384)
    windows.Process.return_value.ionice.assert_called_once_with(0)

    windows.Process.return_value.nice.side_effect = PermissionError
    cmd = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"]
    assert background.check_output(cmd, input=b"pcm", timeout=5) == b"pcm"
    assert windows.Process.return_value.ionice.call_count == 2


def test_short_lived_probe_and_timeout(windows):
    windows.Process.side_effect = ProcessLookupError
    with pytest.raises(subprocess.CalledProcessError) as error:
        background.run(
            [sys.executable, "-c", "print(42); raise SystemExit(2)"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
    assert error.value.stdout.strip() == "42"
    with pytest.raises(subprocess.TimeoutExpired):
        background.run([sys.executable, "-c", "import time; time.sleep(10)"], timeout=0.1, capture_output=True)
