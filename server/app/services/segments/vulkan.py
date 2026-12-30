"""Shared Vulkan device selection and compute dispatch for local media analysis."""

import contextlib
import ctypes
import json
import os
import sys
import tempfile
from pathlib import Path

MANIFESTS = (Path("/etc/vulkan/icd.d/nvidia_icd.json"), Path("/usr/share/vulkan/icd.d/nvidia_icd.json"))


def configure_headless() -> None:
    # Called inside the disposable analysis worker before wgpu loads Vulkan.
    if sys.platform != "linux" or any(
        k in os.environ for k in ("VK_DRIVER_FILES", "VK_ICD_FILENAMES", "VK_ADD_DRIVER_FILES")
    ):
        return
    try:
        ctypes.CDLL("libGLX_nvidia.so.0")
        return
    except OSError:
        pass
    for manifest in MANIFESTS:
        try:
            data = json.loads(manifest.read_text())
            if data["ICD"]["library_path"] != "libGLX_nvidia.so.0":
                continue
            ctypes.CDLL("libEGL_nvidia.so.0")
            data["ICD"]["library_path"] = "libEGL_nvidia.so.0"
            with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as copy:
                json.dump(data, copy)
            os.environ["VK_ADD_DRIVER_FILES"] = copy.name
            return
        except OSError, ValueError, KeyError, TypeError:
            continue


def report_fallback():
    if path := os.getenv("FERELIX_GPU_FALLBACK"):
        with contextlib.suppress(OSError):
            Path(path).touch()


def adapters():
    import wgpu

    seen = {}
    for adapter in wgpu.gpu.enumerate_adapters_sync():
        info = adapter.info
        if info["backend_type"] != "Vulkan" or info["adapter_type"] not in ("IntegratedGPU", "DiscreteGPU"):
            continue
        key = (info["vendor_id"], info["device_id"])
        ordinal = seen.get(key, 0)
        seen[key] = ordinal + 1
        yield (
            adapter,
            {
                "vendor": key[0],
                "model": key[1],
                "ordinal": ordinal,
                "integrated": info["adapter_type"] == "IntegratedGPU",
                "name": info["device"],
            },
        )


def select(vendor):
    target = os.getenv("FERELIX_ANALYSIS_ADAPTER")
    if target:
        selector = json.loads(target)
        for adapter, item in adapters():
            if [item["vendor"], item["model"], item["ordinal"]] == selector:
                return adapter
        raise RuntimeError("Reserved Vulkan adapter unavailable")
    vendor_id = {"nvidia": 0x10DE, "amd": 0x1002, "intel": 0x8086, "gpu": None}[vendor]
    if vendor == "gpu" and (node := os.getenv("FERELIX_ANALYSIS_RENDER_NODE")):
        vendor_id = int((Path("/sys/class/drm") / Path(node).name / "device/vendor").read_text(), 16)
    for adapter, item in adapters():
        if vendor_id is None or item["vendor"] == vendor_id:
            return adapter
    raise RuntimeError(f"No physical Vulkan adapter for {vendor}")


class Device:
    def __init__(self, vendor):
        adapter = select(vendor)
        self.name = adapter.info["device"]
        self.device = adapter.request_device_sync()


class Kernel:
    """One reusable WGSL pipeline with a resident parameter buffer."""

    def __init__(self, context, source, params):
        import wgpu

        self.device = d = context.device
        self.params = d.create_buffer_with_data(data=params, usage=wgpu.BufferUsage.STORAGE)
        self.pipeline = d.create_compute_pipeline(
            layout="auto", compute={"module": d.create_shader_module(code=source), "entry_point": "score"}
        )
        self.layout = self.pipeline.get_bind_group_layout(0)

    def run(self, data, count, groups):
        import wgpu

        d = self.device
        inputs = d.create_buffer_with_data(data=data, usage=wgpu.BufferUsage.STORAGE)
        try:
            outputs = d.create_buffer(size=4 * count, usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC)
            try:
                group = d.create_bind_group(
                    layout=self.layout,
                    entries=[
                        {"binding": i, "resource": {"buffer": buf}}
                        for i, buf in enumerate((self.params, inputs, outputs))
                    ],
                )
                enc = d.create_command_encoder()
                op = enc.begin_compute_pass()
                op.set_pipeline(self.pipeline)
                op.set_bind_group(0, group)
                op.dispatch_workgroups(*groups)
                op.end()
                d.queue.submit([enc.finish()])
                return d.queue.read_buffer(outputs).cast("f")
            finally:
                outputs.destroy()
        finally:
            inputs.destroy()


if __name__ == "__main__":
    if "nvidia" in sys.argv:
        configure_headless()
    print(json.dumps([info for _, info in adapters()]))
