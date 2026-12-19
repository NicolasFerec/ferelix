"""Encoder pause/resume hysteresis and stop safety."""

import os
import signal
from unittest.mock import MagicMock

import pytest

from app.services.transcoding.throttling import PlaybackBuffer, resume_before_stop


@pytest.fixture
def process(monkeypatch):
    process = MagicMock(returncode=None)
    if os.name == "nt":
        monkeypatch.setattr("psutil.Process", lambda _pid: process)
    return process


def assert_paused(process):
    if os.name == "nt":
        process.suspend.assert_called_once_with()
    else:
        process.send_signal.assert_called_once_with(signal.SIGSTOP)


@pytest.mark.parametrize("start", [0.0, 600.0])
def test_playback_buffer_pauses_then_resumes_without_flapping(start, process):
    buffer = PlaybackBuffer("session", start_time=start, position=start)
    buffer.encoded_duration = 119.0
    assert buffer.reconcile(process) is False
    buffer.encoded_duration = 120.0
    assert buffer.reconcile(process) is True
    assert_paused(process)
    buffer.position += 59.0
    assert buffer.reconcile(process) is False
    buffer.position += 1.0
    assert buffer.reconcile(process) is True
    if os.name == "nt":
        process.resume.assert_called_once_with()
    else:
        assert process.send_signal.call_args.args == (signal.SIGCONT,)
    assert buffer.paused is False


def test_stop_resumes_paused_encoder_before_quit(process):
    resume_before_stop(process)
    if os.name == "nt":
        process.resume.assert_called_once_with()
    else:
        process.send_signal.assert_called_once_with(signal.SIGCONT)


def test_old_heartbeat_does_not_resume_new_encoder(process):
    from app.services.transcoder import FFmpegTranscoder

    transcoder = object.__new__(FFmpegTranscoder)
    buffer = PlaybackBuffer("session", generation=2, encoded_duration=120, paused=True)
    transcoder._playback_buffers = {"job": buffer}
    transcoder._active_jobs = {"job": process}
    transcoder.update_playback_position("session", 100, generation=1)
    assert buffer.position == 0
    assert buffer.paused
    process.send_signal.assert_not_called()
    process.resume.assert_not_called()
    process.suspend.assert_not_called()


def test_encoder_does_not_pause_before_the_first_playlist_is_ready(process):
    buffer = PlaybackBuffer("session", encoded_duration=300, ready=False)
    assert buffer.reconcile(process) is False
    process.send_signal.assert_not_called()
    process.resume.assert_not_called()
    process.suspend.assert_not_called()
    buffer.ready = True
    assert buffer.reconcile(process) is True
    assert_paused(process)


def test_handoff_margin_accounts_for_elapsed_playback(monkeypatch):
    buffer = PlaybackBuffer("viewer", position=100, position_at=10)
    monkeypatch.setattr("app.services.transcoding.throttling.monotonic", lambda: 13)
    assert buffer.can_switch(107)
    assert not buffer.can_switch(106)
