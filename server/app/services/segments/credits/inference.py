"""Batch both RGB classifiers. The optional WGPU path keeps model weights resident."""

import os
import sys
from array import array
from itertools import chain
from math import isfinite
from pathlib import Path

from .detector import features, probability


def cpu_scores(times, vectors, model):
    return (
        [probability(row, model["temporal"]) for row in features(times, vectors)],
        [probability(row, model["frame"]) for row in vectors],
    )


def pack(net, n):
    if (
        len(net["mean"]) != n
        or len(net["scale"]) != n
        or len(net["weights"]) != 16
        or len(net["bias"]) != 16
        or len(net["output"]) != 16
        or any(len(row) != n for row in net["weights"])
        or any(v <= 0 for v in net["scale"])
    ):
        raise ValueError("Expected 16 hidden units and matching RGB features")
    return [
        *net["mean"],
        *net["scale"],
        *chain.from_iterable(net["weights"]),
        *net["bias"],
        *net["output"],
        net["offset"],
    ]


class GPU:
    def __init__(self, model, vendor="gpu", shared=None):
        import wgpu

        self.model = model
        self.n = model["n"]
        weights = array("f", pack(model["temporal"], 2 * self.n) + pack(model["frame"], self.n))
        if shared:
            self.name = shared.name
            self.device = d = shared.device
        else:
            vendor_id = {"nvidia": 0x10DE, "amd": 0x1002, "intel": 0x8086, "gpu": None}[vendor]
            if vendor == "gpu" and (node := os.getenv("FERELIX_ANALYSIS_RENDER_NODE")):
                vendor_id = int((Path("/sys/class/drm") / Path(node).name / "device/vendor").read_text(), 16)
            adapter = next(
                (
                    a
                    for a in wgpu.gpu.enumerate_adapters_sync()
                    if a.info["adapter_type"] in ("IntegratedGPU", "DiscreteGPU")
                    and a.info["backend_type"] == "Vulkan"
                    and (vendor_id is None or a.info["vendor_id"] == vendor_id)
                ),
                None,
            )
            if adapter is None:
                raise RuntimeError(f"No physical Vulkan adapter for {vendor}")
            self.name = adapter.info["device"]
            self.device = d = adapter.request_device_sync()
        self.weights = d.create_buffer_with_data(data=weights, usage=wgpu.BufferUsage.STORAGE)
        source = Path(__file__).with_name("scores.wgsl").read_text().replace("FEATURE_COUNT", str(self.n))
        self.pipeline = d.create_compute_pipeline(
            layout="auto",
            compute={
                "module": d.create_shader_module(code=source),
                "entry_point": "score",
            },
        )
        self.layout = self.pipeline.get_bind_group_layout(0)

    def scores(self, times, vectors):
        import wgpu

        if not times:
            if vectors:
                raise ValueError("Unmatched input")
            return [], []
        if any(len(x) != self.n for x in vectors):
            raise ValueError("Invalid feature vector")
        data = array("f", chain.from_iterable(features(times, vectors)))
        d = self.device
        inputs = d.create_buffer_with_data(data=data, usage=wgpu.BufferUsage.STORAGE)
        outputs = d.create_buffer(
            size=8 * len(times),
            usage=wgpu.BufferUsage.STORAGE | wgpu.BufferUsage.COPY_SRC,
        )
        try:
            group = d.create_bind_group(
                layout=self.layout,
                entries=[
                    {"binding": i, "resource": {"buffer": buf}} for i, buf in enumerate([self.weights, inputs, outputs])
                ],
            )
            enc = d.create_command_encoder()
            op = enc.begin_compute_pass()
            op.set_pipeline(self.pipeline)
            op.set_bind_group(0, group)
            op.dispatch_workgroups(len(times))
            op.end()
            d.queue.submit([enc.finish()])
            y = d.queue.read_buffer(outputs).cast("f").tolist()
            if not all(isfinite(x) and 0 <= x <= 1 for x in y):
                raise ArithmeticError("Invalid GPU prediction")
            return y[::2], y[1::2]
        finally:
            inputs.destroy()
            outputs.destroy()


def classify(times, vectors, model, backend="cpu"):
    if isinstance(backend, Predictor):
        if backend.model is not model:
            raise ValueError("Predictor loaded with another model")
        return backend.scores(times, vectors)
    engine = Predictor(model, backend)
    result = engine.scores(times, vectors)
    if engine.accelerator:
        print(f"Vulkan inference on {engine.accelerator.name}", file=sys.stderr)
    return result


class Predictor:
    """Reusable per-worker classifier. Keep both sets of weights on one device."""

    def __init__(self, model, backend, *, shared=None):
        self.backend = backend
        self._specialist = None
        self.model = model
        self.visual = model.get("visual")
        if self.visual and not 0 <= model["audio_weight"] <= 1:
            raise ValueError("Invalid audio weight")
        self.accelerator = None
        self.other = None
        if backend == "cpu":
            return
        vendor = os.getenv("FERELIX_ANALYSIS_VENDOR", "gpu") if backend == "auto" else backend
        try:
            self.accelerator = GPU(model, vendor, shared=shared)
            if self.visual:
                self.other = GPU(self.visual, vendor, shared=self.accelerator)
        except Exception as exc:
            if backend != "auto":
                raise
            print(f"GPU unavailable ({exc}), using CPU", file=sys.stderr)
            self.accelerator = self.other = None
        self.auto = backend == "auto"

    def specialist(self):
        """Share the adapter and upload optional illustrated weights only once."""
        if "illustrated" not in self.model:
            return self
        if self._specialist is None:
            self._specialist = Predictor(
                self.model["illustrated"],
                self.backend if self.accelerator else "cpu",
                shared=self.accelerator,
            )
        return self._specialist

    def scores(self, times, vectors):
        def run(net, gpu, v):
            if gpu is None:
                return cpu_scores(times, v, net)
            return gpu.scores(times, v)

        try:
            if self.visual and vectors and all(len(row) == self.visual["n"] for row in vectors):
                return run(self.visual, self.other, vectors)
            a = run(self.model, self.accelerator, vectors)
            if not self.visual:
                return a
            b = run(self.visual, self.other, [row[: self.visual["n"]] for row in vectors])
            w = self.model["audio_weight"]
            return tuple([w * u + (1 - w) * v for u, v in zip(x, y, strict=True)] for x, y in zip(a, b, strict=True))
        except Exception as exc:
            if not self.accelerator or not self.auto:
                raise
            print(f"GPU inference failed ({exc}), using CPU", file=sys.stderr)
            self.accelerator = self.other = None
            return self.scores(times, vectors)
