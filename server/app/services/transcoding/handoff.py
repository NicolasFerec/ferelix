"""Transactional HLS continuation. Never expose a partial or unverified replacement."""

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from app.services.transcoding.commands import HlsCommandOptions


def inspect_segment(path: Path, probe: str) -> dict[str, Any]:
    raw = subprocess.run(
        [
            probe,
            "-v",
            "error",
            "-show_entries",
            "stream=index,id,codec_type,codec_name,width,height,pix_fmt,sample_rate,channels,color_transfer:packet=stream_index,pts_time,duration_time,flags",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=4,
    )
    data = json.loads(raw.stdout)
    result = {}
    for stream in data["streams"]:
        packets = [p for p in data["packets"] if p["stream_index"] == stream["index"]]
        kind = stream["codec_type"]
        if kind == "video" and "K" not in packets[0]["flags"]:
            raise ValueError("Not a random access point")
        result[kind] = (
            stream,
            min(float(p["pts_time"]) for p in packets),
            max(float(p["pts_time"]) + float(p["duration_time"]) for p in packets),
        )
    if "video" not in result:
        raise ValueError("Missing video")
    return result


def mark_discontinuity(path: Path, streams: set[int]) -> None:
    """Restore FFmpeg's initial_discontinuity flag when skipping staged segments.

    A playlist discontinuity alone does not reset every MPEG-TS demuxer's
    per-PID continuity counter. Only touch the unpublished staging file.
    """
    with path.open("r+b") as stream:
        for _ in range(4096):
            packet = stream.read(188)
            if len(packet) != 188 or packet[0] != 0x47:
                break
            pid = ((packet[1] & 31) << 8) | packet[2]
            if pid not in streams:
                continue
            if not (packet[1] & 0x40 and packet[3] & 0x20 and 1 <= packet[4] <= 183):
                raise ValueError("No adaptation flags at stream boundary")
            stream.seek(5 - 188, os.SEEK_CUR)
            stream.write(bytes([packet[5] | 0x80]))
            stream.seek(188 - 6, os.SEEK_CUR)
            streams.remove(pid)
            if not streams:
                return
    raise ValueError("Missing MPEG-TS stream boundary")


def validate(before: dict[str, Any], first: Path, probe: str) -> None:
    after = inspect_segment(first, probe)
    if before.keys() != after.keys():
        raise ValueError("Track change")
    for kind, (stream, start, _) in after.items():
        old, _, end = before[kind]
        tolerance = 0.055 if kind == "video" else (0.025 if stream["codec_name"] == "aac" else 0.095)
        if stream != old or abs(start - end) > tolerance:
            raise ValueError(f"{kind} continuity check failed ({start - end:.3f}s)")
    if "audio" in after and abs(after["audio"][1] - after["video"][1]) > 0.15:
        raise ValueError("Audio drift")


@dataclass
class Splice:
    public: Path
    prefix: str
    options: HlsCommandOptions
    number: int
    before: dict[str, Any]
    probe: str
    overlap_duration: float = 0
    skipped: int = 0
    published: int = 0
    last_stamp: tuple[int, int] | None = None

    @classmethod
    def prepare(cls, o: HlsCommandOptions, ffmpeg: str = "ffmpeg") -> Splice:
        public = Path(o.playlist_path)
        prefix = public.read_text()
        segments = re.findall(r"^segment_(\d+)\.ts$", prefix, re.MULTILINE)
        durations = re.findall(r"^#EXTINF:([\d.]+)", prefix, re.MULTILINE)
        if not segments or list(map(int, segments)) != list(range(len(durations))) or "#EXT-X-ENDLIST" in prefix:
            raise ValueError("Not a continuing MPEG-TS event")
        start = (o.start_time or 0) + sum(map(float, durations))
        sibling = Path(ffmpeg).with_name("ffprobe.exe" if Path(ffmpeg).suffix.lower() == ".exe" else "ffprobe")
        probe = str(sibling) if sibling.exists() else "ffprobe"
        before = inspect_segment(public.parent / f"segment_{len(segments) - 1:03d}.ts", probe)
        # The TS muxer cuts on video DTS. B frames can leave audio ending
        # before the next video PTS. Account for the native AAC encoder's
        # 1024-sample priming delay at the 48 kHz rate used by the builder.
        offset = 0.0
        if o.audio_codec == "aac" and "audio" in before:
            offset = before["audio"][2] - before["video"][2] + 1024 / 48000
            if abs(offset) > 0.15:
                raise ValueError("Unsafe audio boundary")
        stage = Path(tempfile.mkdtemp(dir=public.parent, prefix=".move-"))
        return cls(
            public,
            prefix,
            replace(
                o,
                start_time=round(start, 5),
                audio_offset=offset if abs(offset) > 0.001 else 0,
                playlist_path=str(stage / "next.m3u8"),
                segment_pattern=str(stage / "segment_%03d.ts"),
            ),
            len(segments),
            before,
            probe,
        )

    @property
    def playlist(self) -> Path:
        return Path(self.options.playlist_path)

    @property
    def boundary(self) -> float:
        return (self.options.start_time or 0) + self.overlap_duration

    def verify(self, *, reserve: int = 1) -> bool:
        """Catch up with a still-running encoder without rewriting its published segments."""
        current = self.public.read_text()
        if not current.startswith(self.prefix) or "#EXT-X-ENDLIST" in current:
            raise ValueError("Original playlist changed or ended")
        overlap = current[len(self.prefix) :]
        extra = re.findall(r"^segment_(\d+)\.ts$", overlap, re.MULTILINE)
        durations = re.findall(r"^#EXTINF:([\d.]+)", overlap, re.MULTILINE)
        first = self.number + self.skipped
        if list(map(int, extra)) != list(range(first, first + len(durations))):
            raise ValueError("Original sequence changed")
        first += len(extra)
        staged = self.playlist.read_text()
        numbers = re.findall(r"^segment_(\d+)\.ts$", staged, re.MULTILINE)
        if self.number + len(numbers) < first + reserve:
            return False
        before = self.before
        if extra:
            before = inspect_segment(self.public.parent / f"segment_{first - 1:03d}.ts", self.probe)
        candidate = self.playlist.parent / f"segment_{first:03d}.ts"
        if extra:
            mark_discontinuity(candidate, {int(track[0]["id"], 0) for track in before.values()})
        validate(before, candidate, self.probe)
        if self.public.read_text() != current:
            return False
        self.before = before
        self.prefix = current
        self.skipped += len(extra)
        self.overlap_duration += sum(map(float, durations))
        return True

    def publish(self) -> None:
        stat = self.playlist.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        if self.last_stamp == stamp:
            return
        content = self.playlist.read_text()
        entries = content[content.index("#EXTINF:") :]
        if self.skipped:
            entries = "#EXTINF:" + entries.split("#EXTINF:", self.skipped + 1)[-1]
        segments = re.findall(r"^segment_(\d+)\.ts$", entries, re.MULTILINE)
        if len(segments) <= self.published and "#EXT-X-ENDLIST" not in entries:
            return
        for offset in range(self.published, len(segments)):
            number = self.number + self.skipped + offset
            if int(segments[offset]) != number:
                raise ValueError("HLS sequence gap")
            name = f"segment_{number:03d}.ts"
            # The old encoder may have an unlisted file at this index.
            tmp = self.public.parent / ".link"
            tmp.unlink(missing_ok=True)
            os.link(self.playlist.parent / name, tmp)
            tmp.replace(self.public.parent / name)
        tmp = self.public.with_suffix(".new")
        tmp.write_text(self.prefix.rstrip() + "\n#EXT-X-DISCONTINUITY\n" + entries)
        tmp.replace(self.public)
        self.published = len(segments)
        self.last_stamp = stamp
