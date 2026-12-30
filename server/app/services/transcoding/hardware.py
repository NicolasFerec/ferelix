"""Hardware encoder detection for ffmpeg."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.services.transcoding.hdr import HDR_SAMPLES, HdrPipeline, probe_hdr
from app.services.transcoding.telemetry import drm_power_limit, nvidia_boards

logger = logging.getLogger(__name__)

CodecName = str

SOFTWARE_DEVICE_ID = "software"
AUTO_DEVICE_ID = "auto"

SOFTWARE_ENCODERS: dict[str, tuple[str, list[str]]] = {
    "h264": ("libx264", ["-preset", "veryfast", "-profile:v", "high"]),
    "hevc": ("libx265", ["-preset", "veryfast"]),
}

HARDWARE_ENCODERS: dict[str, dict[str, str]] = {
    "amf": {"h264": "h264_amf", "hevc": "hevc_amf", "av1": "av1_amf"},
    "nvidia": {
        "h264": "h264_nvenc",
        "hevc": "hevc_nvenc",
        "av1": "av1_nvenc",
    },
    "qsv": {
        "h264": "h264_qsv",
        "hevc": "hevc_qsv",
        "av1": "av1_qsv",
    },
    "vaapi": {
        "h264": "h264_vaapi",
        "hevc": "hevc_vaapi",
        "av1": "av1_vaapi",
    },
}

HARDWARE_DECODERS: dict[str, dict[str, str]] = {
    "nvidia": {
        "h264": "h264_cuvid",
        "hevc": "hevc_cuvid",
        "vp9": "vp9_cuvid",
        "av1": "av1_cuvid",
    },
    "qsv": {
        "h264": "h264_qsv",
        "hevc": "hevc_qsv",
        "vp9": "vp9_qsv",
        "av1": "av1_qsv",
    },
}

GPU_DECODE_SAMPLE_ENCODERS: dict[str, tuple[str, ...]] = {
    "h264": ("libx264",),
    "hevc": ("libx265",),
    "vp9": ("libvpx-vp9",),
    "av1": ("libaom-av1", "libsvtav1", "librav1e"),
}

GPU_DECODE_SAMPLE_SIZE = "256x256"

CODEC_ALIASES = {
    "h265": "hevc",
    "libx265": "hevc",
    "libx264": "h264",
}

VAAPI_DECODE_SAMPLE_ENCODERS: dict[str, tuple[str, str, str]] = {
    "h264": ("libx264", "h264", "h264"),
    "hevc": ("libx265", "hevc", "hevc"),
}


class HardwareCodecCapability(BaseModel):
    """Encode/decode support for one video codec."""

    codec: str
    can_decode: bool = False
    can_encode: bool = False
    source: str = "ffmpeg"


class HardwareDeviceInfo(BaseModel):
    """Detected hardware transcoding device exposed to the admin UI."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    type: str
    name: str
    path: str | None = None
    index: int | None = None
    available: bool = True
    physical_id: str = ""
    integrated: bool = False
    hdr_paths: list[str] = Field(default_factory=list)
    capabilities: list[HardwareCodecCapability] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class HardwareAccelerationStatus(BaseModel):
    """Current hardware acceleration state."""

    ffmpeg_path: str
    selected_device: str
    active_device_id: str | None = None
    devices: list[HardwareDeviceInfo] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


@dataclass(slots=True)
class HardwareDevice:
    """Internal representation of a tested hardware transcoding target."""

    id: str
    type: str
    name: str
    path: str | None = None
    index: int | None = None
    encoders: dict[CodecName, str] = field(default_factory=dict)
    decoders: set[CodecName] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    hdr: dict[tuple[str, str], HdrPipeline] = field(default_factory=dict)

    pci: str | None = None
    power_limit: float | None = None
    integrated: bool = False
    adapter: tuple[int, int, int] | None = None  # Worker-local Vulkan vendor, model and ordinal

    @property
    def energy_order(self) -> tuple[bool, float, str]:
        # A stable proxy when there is no workload yet. Live power varies with load.
        return (not self.integrated, self.power_limit or float("inf"), self.physical_id)

    @property
    def physical_id(self) -> str:
        return self.pci or self.path or self.id

    @property
    def available(self) -> bool:
        return bool(self.encoders)

    def to_info(self) -> HardwareDeviceInfo:
        codecs = sorted(set(self.encoders) | self.decoders)
        return HardwareDeviceInfo(
            id=self.id,
            type=self.type,
            name=self.name,
            path=self.path,
            index=self.index,
            available=self.available,
            physical_id=self.physical_id,
            integrated=self.integrated,
            hdr_paths=[f"{codec} 10-bit {transfer} → {graph.name}" for (codec, transfer), graph in self.hdr.items()],
            capabilities=[
                HardwareCodecCapability(
                    codec=codec,
                    can_decode=codec in self.decoders,
                    can_encode=codec in self.encoders,
                )
                for codec in codecs
            ],
            warnings=self.warnings,
        )


class HardwareAcceleration:
    """Detect and select available hardware encoders."""

    def __init__(self, ffmpeg_path: str = "ffmpeg", selected_device: str | None = None):
        self.ffmpeg_path = ffmpeg_path
        self.selected_device = selected_device or os.getenv("FERELIX_HW_ACCEL_DEVICE", AUTO_DEVICE_ID)
        self.devices: list[HardwareDevice] = []
        self.warnings: list[str] = []
        self._detected = False

    @property
    def nvenc_available(self) -> bool:
        """Compatibility shim for older command-builder checks."""
        return any(device.type == "nvidia" and device.available for device in self.devices)

    @property
    def qsv_available(self) -> bool:
        """Compatibility shim for older command-builder checks."""
        return any(device.type == "qsv" and device.available for device in self.devices)

    @property
    def vaapi_available(self) -> bool:
        """Compatibility shim for older command-builder checks."""
        return any(device.type == "vaapi" and device.available for device in self.devices)

    @property
    def vaapi_device(self) -> str | None:
        """Compatibility shim for older command-builder checks."""
        active_device = self.get_active_device()
        if active_device and active_device.type == "vaapi":
            return active_device.path
        return None

    def detect(self, *, force: bool = False) -> None:
        """Detect available hardware encoders in the current runtime context."""
        if self._detected and not force:
            return

        self._detected = True
        # A dashboard refresh runs on a worker thread. Keep the last complete
        # snapshot available to playback until all probes have finished.
        try:
            encoders_output = self._run_ffmpeg("-encoders")
            decoders_output = self._run_ffmpeg("-decoders")
            hwaccels_output = self._run_ffmpeg("-hwaccels")
        except Exception as exc:
            message = f"Hardware acceleration detection failed: {exc}"
            self.warnings = [message]
            logger.warning(message, exc_info=True)
            return

        devices = self._detect_nvidia_devices(encoders_output, decoders_output)
        devices.extend(self._detect_qsv_devices(encoders_output, decoders_output, hwaccels_output))
        if os.name == "nt":
            self._windows_devices(devices, encoders_output, hwaccels_output)
        else:
            devices.extend(self._detect_vaapi_devices(encoders_output, hwaccels_output))
        slots = nvidia_boards() if any(d.type == "nvidia" for d in devices) else {}
        for device in devices:
            if device.path:
                node = Path(device.path)
                device.pci = self._vaapi_pci_slot(node)
                device.power_limit = drm_power_limit(node)
                device.integrated = bool(
                    (device.pci or "").endswith("00:02.0")
                    or re.search(
                        r"phoenix|renoir|raven|rembrandt|raphael|cezanne|strix|lunar lake|meteor lake|integrated",
                        device.name,
                        re.IGNORECASE,
                    )
                )
            else:
                device.pci, device.power_limit = slots.get(device.id, (None, None))
            if "h264" in device.encoders and device.type != "amf":
                self._probe_hdr_paths(device, encoders_output)
        self.devices = devices
        self.warnings = []

        if not any(device.available for device in self.devices):
            logger.info("No hardware acceleration available, using software encoding")

    def _probe_hdr_paths(self, device: HardwareDevice, encoders_output: str) -> None:
        for source, (sample_encoder, *_) in HDR_SAMPLES.items():
            if source not in device.decoders or sample_encoder not in encoders_output:
                continue
            paths = probe_hdr(
                self.ffmpeg_path,
                device.type,
                device.path,
                device.index,
                device.encoders["h264"],
                self._encoder_args(device),
                source=source,
            )
            for transfer, pipeline in paths.items():
                device.hdr[source, transfer] = pipeline
        logger.info("HDR paths for %s: %s", device.id, {key: graph.name for key, graph in device.hdr.items()})

    def refresh(self) -> HardwareAccelerationStatus:
        """Force a fresh hardware detection pass and return the resulting status."""
        self.detect(force=True)
        return self.status()

    def set_selected_device(self, selected_device: str | None) -> None:
        """Select the preferred hardware device for future transcodes."""
        self.selected_device = selected_device or AUTO_DEVICE_ID

    def status(self) -> HardwareAccelerationStatus:
        """Return the current detection and selection state."""
        self.detect()
        active_device = self.get_active_device()
        warnings = list(self.warnings)
        if self.selected_device not in {AUTO_DEVICE_ID, SOFTWARE_DEVICE_ID} and not self._device_by_id(
            self.selected_device
        ):
            warnings.append(f"Selected hardware device '{self.selected_device}' was not detected")

        return HardwareAccelerationStatus(
            ffmpeg_path=self.ffmpeg_path,
            selected_device=self.selected_device,
            active_device_id=active_device.id if active_device and self.selected_device == active_device.id else None,
            devices=[device.to_info() for device in sorted(self.devices, key=lambda d: d.energy_order)],
            warnings=warnings,
        )

    def get_active_device(self) -> HardwareDevice | None:
        """Return the selected available hardware device, if any."""
        self.detect()
        if self.selected_device == SOFTWARE_DEVICE_ID:
            return None

        if self.selected_device != AUTO_DEVICE_ID:
            selected = self._device_by_id(self.selected_device)
            if selected and selected.available:
                return selected

        return next((device for device in self.devices if device.available), None)

    def get_video_encoder(self, codec: str = "h264") -> tuple[str, list[str]]:
        """Return the best encoder and args for the requested video codec."""
        _, encoder, args = self.select_encoder(codec)
        return encoder, args

    def select_encoder(
        self, codec: str, *, source: str = "", hdr_transfer: str | None = None
    ) -> tuple[HardwareDevice | None, str, list[str]]:
        """Choose the device and command together, including on mixed GPU hosts."""
        if codec == "copy":
            return None, "copy", []
        normalized_codec = normalize_video_codec(codec)
        device = self.get_active_device()
        if self.selected_device == AUTO_DEVICE_ID:

            def preference(candidate: HardwareDevice) -> int:
                if hdr_transfer:
                    pipeline = candidate.hdr.get((source, hdr_transfer))
                    return pipeline.priority if pipeline else 0
                return int(source in candidate.decoders)

            device = max(
                (candidate for candidate in self.devices if normalized_codec in candidate.encoders),
                key=preference,
                default=None,
            )
        if device and normalized_codec in device.encoders:
            return device, device.encoders[normalized_codec], self._encoder_args(device)
        encoder, args = SOFTWARE_ENCODERS.get(normalized_codec, (codec, []))
        return None, encoder, args

    def _detect_nvidia_devices(self, encoders_output: str, decoders_output: str) -> list[HardwareDevice]:
        if not self._has_any_encoder("nvidia", encoders_output):
            return []

        gpu_rows = self._nvidia_gpu_rows()
        if not gpu_rows:
            device = HardwareDevice(
                id="nvidia:0",
                type="nvidia",
                name=self._nvidia_device_name("NVIDIA GPU"),
                index=0,
            )
            self._populate_nvidia_device(device, encoders_output, decoders_output)
            return [device] if device.available else []

        devices: list[HardwareDevice] = []
        for index, name, uuid in gpu_rows:
            device = HardwareDevice(
                id=f"nvidia:{uuid or index}",
                type="nvidia",
                name=self._nvidia_device_name(name),
                index=index,
            )
            self._populate_nvidia_device(device, encoders_output, decoders_output, index)

            if not device.available:
                device.warnings.append("FFmpeg exposes NVENC, but test encoding failed for this GPU")
            devices.append(device)

        return devices

    def _windows_devices(self, devices: list[HardwareDevice], encoders: str, accelerators: str) -> None:
        try:
            names = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=8,
                check=True,
            ).stdout.splitlines()
        except OSError, subprocess.SubprocessError:
            names = []
        intel = [n for n in names if "intel" in n.lower()]
        if len(intel) == 1:
            for device in devices:
                if device.type == "qsv":
                    device.name = intel[0]
                    device.integrated = bool(re.search(r"U?HD Graphics|Iris", device.name, re.IGNORECASE))
        amd = [n for n in names if re.search(r"AMD|Radeon", n, re.IGNORECASE)]
        device = HardwareDevice(id="amf:auto", type="amf", name=amd[0] if len(amd) == 1 else "AMD AMF")
        for codec, encoder in HARDWARE_ENCODERS["amf"].items():
            if self._has_ffmpeg_component(encoders, encoder) and self._test_encoder(encoder):
                device.encoders[codec] = encoder
        if "d3d11va" in accelerators and (amd or device.available):
            for codec in GPU_DECODE_SAMPLE_ENCODERS:
                if self._test_gpu_decoder(codec, codec, encoders, backend="d3d11va"):
                    device.decoders.add(codec)
        if device.available or device.decoders:
            devices.append(device)

    def _detect_qsv_devices(
        self,
        encoders_output: str,
        decoders_output: str,
        hwaccels_output: str,
    ) -> list[HardwareDevice]:
        if "qsv" not in hwaccels_output and not self._has_any_encoder("qsv", encoders_output):
            return []

        nodes: list[str | None] = [
            str(p) for p in sorted(Path("/dev/dri").glob("renderD*")) if self._vaapi_vendor_id(p) == "0x8086"
        ]
        devices = []
        for i, path in enumerate(nodes or [None]):
            device = HardwareDevice(
                id="qsv:auto" if not i else f"qsv:{path}",
                type="qsv",
                path=path,
                name="Intel Quick Sync" + (" " + path if path else ""),
            )
            for codec, encoder in HARDWARE_ENCODERS["qsv"].items():
                if self._has_ffmpeg_component(encoders_output, encoder) and self._test_encoder(encoder, None, path):
                    device.encoders[codec] = encoder
            if device.available:
                for codec, decoder in HARDWARE_DECODERS["qsv"].items():
                    if self._has_ffmpeg_component(decoders_output, decoder) and self._test_gpu_decoder(
                        codec, decoder, encoders_output, None, path, backend="qsv"
                    ):
                        device.decoders.add(codec)
                devices.append(device)
        return devices

    def _populate_nvidia_device(
        self,
        device: HardwareDevice,
        encoders_output: str,
        decoders_output: str,
        index: int | None = None,
    ) -> None:
        output_args = ["-gpu", str(index)] if index is not None else None
        for codec, encoder in HARDWARE_ENCODERS["nvidia"].items():
            if self._has_ffmpeg_component(encoders_output, encoder) and self._test_encoder(
                encoder,
                output_args=output_args,
            ):
                device.encoders[codec] = encoder

        if not device.available and index is None:
            return

        for codec, decoder in HARDWARE_DECODERS["nvidia"].items():
            if self._has_ffmpeg_component(decoders_output, decoder) and self._test_gpu_decoder(
                codec,
                decoder,
                encoders_output,
                index=index,
            ):
                device.decoders.add(codec)

    def _detect_vaapi_devices(self, encoders_output: str, hwaccels_output: str) -> list[HardwareDevice]:
        if not self._has_any_encoder("vaapi", encoders_output):
            return []

        devices: list[HardwareDevice] = []
        for render_device in sorted(Path("/dev/dri").glob("renderD*")):
            advertised, adapter = self._vainfo(render_device)
            device = HardwareDevice(
                id=f"vaapi:{render_device}",
                type="vaapi",
                name=self._vaapi_device_name(render_device, adapter),
                path=str(render_device),
            )
            for codec, encoder in HARDWARE_ENCODERS["vaapi"].items():
                if self._has_ffmpeg_component(encoders_output, encoder) and self._test_vaapi_encoder(
                    str(render_device),
                    encoder,
                ):
                    device.encoders[codec] = encoder

            # A failed FFmpeg probe takes precedence over a driver's advertised profile.
            tested = {codec for codec, (enc, _, _) in VAAPI_DECODE_SAMPLE_ENCODERS.items() if enc in encoders_output}
            device.decoders.update(advertised - tested)
            device.decoders.update(self._ffmpeg_vaapi_decoders(render_device, encoders_output, hwaccels_output))
            if not device.available:
                if self._vaapi_vendor_id(render_device) == "0x10de":
                    continue
                device.warnings.append("VAAPI render device exists, but test encoding failed")
            devices.append(device)

        return devices

    def _device_by_id(self, device_id: str) -> HardwareDevice | None:
        return next((device for device in self.devices if device.id == device_id), None)

    def _encoder_args(self, device: HardwareDevice) -> list[str]:
        if device.type == "nvidia":
            args = ["-preset", "p4", "-tune", "hq"]
            if device.index is not None:
                args.extend(["-gpu", str(device.index)])
            return args
        if device.type == "qsv":
            return ["-preset", "faster"]
        return []

    def _run_ffmpeg(self, option: str) -> str:
        result = subprocess.run(
            [self.ffmpeg_path, "-hide_banner", option],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return f"{result.stdout}\n{result.stderr}"

    def _nvidia_gpu_rows(self) -> list[tuple[int, str, str | None]]:
        try:
            result = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=index,name,uuid",
                    "--format=csv,noheader",
                ],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except Exception:
            logger.debug("Hardware probe _nvidia_gpu_rows failed", exc_info=True)
            return []

        if result.returncode != 0:
            return []

        rows: list[tuple[int, str, str | None]] = []
        for line in result.stdout.splitlines():
            parts = [part.strip() for part in line.split(",")]
            if len(parts) < 2:
                continue
            try:
                index = int(parts[0])
            except ValueError:
                continue
            rows.append((index, parts[1], parts[2] if len(parts) > 2 else None))
        return rows

    def _nvidia_device_name(self, name: str) -> str:
        return f"NVENC/NVDEC - {name.removeprefix('NVIDIA ').strip()}"

    def _vaapi_device_name(self, render_device: Path, adapter: str | None = None) -> str:
        pci_slot = self._vaapi_pci_slot(render_device)
        if pci_slot:
            pci_name = self._lspci_device_name(pci_slot)
            if pci_name:
                return f"VAAPI - {pci_name}"

        elif adapter:
            return f"VAAPI - {adapter} (D3D12)"

        for by_path in sorted(Path("/dev/dri/by-path").glob("*-render")):
            try:
                if by_path.resolve() == render_device:
                    return f"VAAPI {render_device.name} ({by_path.name.replace('-render', '')})"
            except OSError:
                continue
        return f"VAAPI {render_device.name}"

    def _vaapi_vendor_id(self, render_device: Path) -> str | None:
        vendor_path = Path("/sys/class/drm") / render_device.name / "device" / "vendor"
        try:
            return vendor_path.read_text(encoding="utf-8").strip().lower()
        except OSError:
            return None

    def _vaapi_pci_slot(self, render_device: Path) -> str | None:
        sys_device = Path("/sys/class/drm") / render_device.name / "device"
        try:
            pci_slot = sys_device.resolve().name
        except OSError:
            return None
        return pci_slot if re.fullmatch(r"[a-fA-F0-9]{4}:[a-fA-F0-9]{2}:[a-fA-F0-9]{2}\.[0-7]", pci_slot) else None

    def _lspci_device_name(self, pci_slot: str) -> str | None:
        try:
            result = subprocess.run(
                ["lspci", "-s", pci_slot],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except Exception:
            logger.debug("Hardware probe _lspci_device_name failed", exc_info=True)
            return None

        if result.returncode != 0:
            return None

        line = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
        if not line:
            return None

        name = line.split(": ", 1)[1].strip() if ": " in line else line
        return self._clean_pci_device_name(name)

    def _clean_pci_device_name(self, name: str) -> str:
        cleaned = re.sub(r"\s*\(rev [^)]+\)$", "", name).strip()
        for prefix in (
            "Advanced Micro Devices, Inc. [AMD/ATI] ",
            "Advanced Micro Devices, Inc. ",
            "Intel Corporation ",
            "NVIDIA Corporation ",
        ):
            if cleaned.startswith(prefix):
                cleaned = cleaned.removeprefix(prefix).strip()
                break

        match = re.search(r"\[([^\]]+)\]$", cleaned)
        if match:
            cleaned = match.group(1).strip()

        return cleaned

    def _vainfo(self, render_device: Path) -> tuple[set[str], str | None]:
        try:
            result = subprocess.run(
                ["vainfo", "--display", "drm", "--device", str(render_device)],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except Exception:
            logger.debug("Hardware probe _vainfo failed", exc_info=True)
            return set(), None

        if result.returncode != 0:
            return set(), None

        output = f"{result.stdout}\n{result.stderr}"
        decoders: set[str] = set()
        for codec, profiles in {
            "h264": ("VAProfileH264",),
            "hevc": ("VAProfileHEVC",),
            "av1": ("VAProfileAV1",),
            "vp9": ("VAProfileVP9",),
        }.items():
            if any(
                any(profile in line and "VAEntrypointVLD" in line for line in output.splitlines())
                for profile in profiles
            ):
                decoders.add(codec)
        # Under WSL the DRM node is virtual. Mesa reports the selected adapter.
        match = re.search(r"Driver version:.*?D3D12 \((.+)\)", output, re.IGNORECASE)
        return decoders, match.group(1).strip() if match else None

    def _ffmpeg_vaapi_decoders(
        self,
        render_device: Path,
        encoders_output: str,
        hwaccels_output: str,
    ) -> set[str]:
        if "vaapi" not in hwaccels_output:
            return set()

        decoders: set[str] = set()
        for codec, (sample_encoder, bitstream_format, extension) in VAAPI_DECODE_SAMPLE_ENCODERS.items():
            if not self._has_ffmpeg_component(encoders_output, sample_encoder):
                continue
            if self._test_vaapi_decoder(render_device, sample_encoder, bitstream_format, extension):
                decoders.add(codec)
        return decoders

    def _test_vaapi_decoder(
        self,
        render_device: Path,
        sample_encoder: str,
        bitstream_format: str,
        extension: str,
    ) -> bool:
        try:
            with tempfile.TemporaryDirectory(prefix="ferelix-hw-probe-") as temp_dir:
                sample_path = Path(temp_dir) / f"sample.{extension}"
                create_sample = subprocess.run(
                    [
                        self.ffmpeg_path,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        "testsrc2=s=256x256:d=0.2",
                        "-frames:v",
                        "3",
                        "-c:v",
                        sample_encoder,
                        "-f",
                        bitstream_format,
                        str(sample_path),
                    ],
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
                if create_sample.returncode != 0:
                    return False

                decode_sample = subprocess.run(
                    [
                        self.ffmpeg_path,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-hwaccel",
                        "vaapi",
                        "-hwaccel_device",
                        str(render_device),
                        "-hwaccel_output_format",
                        "vaapi",
                        "-f",
                        bitstream_format,
                        "-i",
                        str(sample_path),
                        # FFmpeg can silently fall back to software and exit 0.
                        # Require a GPU frame from the 8-bit sample before discarding it.
                        "-vf",
                        "hwdownload,format=nv12",
                        "-frames:v",
                        "1",
                        "-f",
                        "null",
                        "-",
                    ],
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
                return decode_sample.returncode == 0
        except Exception:
            logger.debug("Hardware probe _test_vaapi_decoder failed", exc_info=True)
            return False

    def _has_any_encoder(self, device_type: str, output: str) -> bool:
        return any(self._has_ffmpeg_component(output, encoder) for encoder in HARDWARE_ENCODERS[device_type].values())

    def _has_ffmpeg_component(self, output: str, name: str) -> bool:
        return name in output

    def _test_encoder(self, encoder: str, output_args: list[str] | None = None, path: str | None = None) -> bool:
        try:
            cmd = [
                self.ffmpeg_path,
                "-hide_banner",
                "-f",
                "lavfi",
                "-i",
                "color=black:s=256x256:d=0.1",
                "-c:v",
                encoder,
            ]
            if path:
                cmd[1:1] = ["-qsv_device", path]
            if output_args:
                cmd.extend(output_args)
            cmd.extend(["-f", "null", "-"])
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=10,
                check=False,
            )
            return result.returncode == 0
        except Exception:
            logger.debug("Hardware probe _test_encoder failed", exc_info=True)
            return False

    def _test_gpu_decoder(
        self,
        codec: str,
        decoder: str,
        encoders_output: str,
        index: int | None = None,
        path: str | None = None,
        *,
        backend: str = "cuda",
    ) -> bool:
        sample_encoders = GPU_DECODE_SAMPLE_ENCODERS.get(codec, ())
        sample_encoder = next(
            (encoder for encoder in sample_encoders if self._has_ffmpeg_component(encoders_output, encoder)),
            None,
        )
        if not sample_encoder:
            logger.debug("Skipping GPU %s decode probe because no sample encoder is available", codec)
            return False

        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                sample_path = Path(tmp_dir) / f"sample-{codec}.mkv"
                encode_sample = subprocess.run(
                    [
                        self.ffmpeg_path,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=black:s={GPU_DECODE_SAMPLE_SIZE}:d=0.2",
                        "-frames:v",
                        "3",
                        "-pix_fmt",
                        "yuv420p",
                        "-c:v",
                        sample_encoder,
                        str(sample_path),
                    ],
                    capture_output=True,
                    timeout=20,
                    check=False,
                )
                if encode_sample.returncode != 0 or not sample_path.exists():
                    logger.debug(
                        "Failed to create GPU %s decode probe sample with %s: %s",
                        codec,
                        sample_encoder,
                        encode_sample.stderr.decode("utf-8", errors="ignore").strip(),
                    )
                    return False

                decode_cmd = [
                    self.ffmpeg_path,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-hwaccel",
                    backend,
                    "-hwaccel_output_format",
                    backend,
                ]
                if backend == "d3d11va":
                    decode_cmd[-1] = "d3d11"
                    decode_cmd[1:1] = ["-init_hw_device", "d3d11va=amd:,vendor_id=0x1002", "-hwaccel_device", "amd"]
                if path:
                    decode_cmd[1:1] = ["-qsv_device", path]
                if index is not None:
                    decode_cmd.extend(["-hwaccel_device", str(index)])
                decode_cmd.extend([
                    "-c:v",
                    decoder,
                    "-i",
                    str(sample_path),
                    "-vf",
                    "hwdownload,format=nv12"
                    if backend == "d3d11va"
                    else f"scale_{backend}=w=160:h=160:format={'nv12' if backend == 'qsv' else 'yuv420p'}",
                    "-f",
                    "null",
                    "-",
                ])
                decode_sample = subprocess.run(
                    decode_cmd,
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
                if decode_sample.returncode != 0:
                    logger.debug(
                        "GPU %s decode probe failed with %s: %s",
                        codec,
                        decoder,
                        decode_sample.stderr.decode("utf-8", errors="ignore").strip(),
                    )
                    return False
                return True
        except Exception as exc:
            logger.debug("GPU %s decode probe raised an exception: %s", codec, exc, exc_info=True)
            return False

    def _test_vaapi_encoder(self, device: str, encoder: str) -> bool:
        frames = 48
        muxer = {"h264_vaapi": "h264", "hevc_vaapi": "hevc", "av1_vaapi": "obu"}[encoder]
        stage = "encode"
        try:
            result = subprocess.run(
                [
                    self.ffmpeg_path,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-xerror",
                    "-vaapi_device",
                    device,
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc2=s=1280x720:r=24:d=2",
                    "-vf",
                    "format=nv12,hwupload",
                    "-c:v",
                    encoder,
                    "-f",
                    muxer,
                    "-frames:v",
                    str(frames),
                    "pipe:1",
                ],
                capture_output=True,
                timeout=10,
                check=False,
            )
            # WSL HEVC can emit headers and a few frames before vaEndPicture fails.
            # Mesa writes this DRM descriptor warning directly to stderr in Docker,
            # even at FFmpeg's error log level. Still require a full decode.
            drm_warning = (
                b"amdgpu: os_same_file_description couldn't determine if two DRM fds reference the same file description.\n"
                b"If they do, bad things may happen!"
            )
            if result.returncode == 0 and result.stdout and result.stderr.strip() in (b"", drm_warning):
                stage = "decode"
                probe = Path(self.ffmpeg_path).with_name("ffprobe")
                result = subprocess.run(
                    [
                        str(probe) if probe.exists() else "ffprobe",
                        "-v",
                        "error",
                        "-f",
                        muxer,
                        "-count_frames",
                        "-show_entries",
                        "stream=nb_read_frames",
                        "-of",
                        "csv=p=0",
                        "pipe:0",
                    ],
                    input=result.stdout,
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
                if result.returncode == 0 and not result.stderr and result.stdout.strip() == str(frames).encode():
                    return True
            logger.warning(
                "VAAPI probe %s on %s failed during %s (exit %d): %s",
                encoder,
                device,
                stage,
                result.returncode,
                result.stderr[-500:].decode(errors="replace")
                or (
                    "no encoded data"
                    if stage == "encode"
                    else f"expected {frames} frames, got {result.stdout.strip()!r}"
                ),
            )
        except subprocess.TimeoutExpired as exc:
            logger.warning("VAAPI probe %s on %s timed out during %s after %ss", encoder, device, stage, exc.timeout)
        except OSError as exc:
            logger.warning("VAAPI probe %s on %s failed during %s: %s", encoder, device, stage, exc)
        return False


def normalize_video_codec(codec: str | None) -> str:
    """Normalize common FFmpeg and media metadata codec aliases."""
    if not codec:
        return ""
    normalized = codec.lower()
    return CODEC_ALIASES.get(normalized, normalized)
