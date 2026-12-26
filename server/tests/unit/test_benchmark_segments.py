import asyncio

from scripts import benchmark_segments as bench


async def test_calibrated_benchmark_falls_back_and_keeps_external_results_separate(monkeypatch):
    device = bench.HardwareDevice("nvidia:0", "nvidia", "GPU")
    attempts = []

    async def plan(*args):
        await asyncio.sleep(0)
        return [(0, 100, [])]

    async def choose(*args):
        await asyncio.sleep(0)
        return device

    async def credits(path, duration, movie, decoder=None, *, regions):
        await asyncio.sleep(0)
        attempts.append(decoder)
        if decoder:
            raise RuntimeError("decoder unavailable")
        return []

    monkeypatch.setattr(bench.video, "plan", plan)
    monkeypatch.setattr(bench.video, "choose", choose)
    monkeypatch.setattr(bench.video, "credits", credits)
    label = [[80000, 100000]]
    entry = {
        "path": "test",
        "duration": 100,
        "height": 720,
        "codec": "hevc",
        "credits": label,
        "intro_skipper": {"credits": label},
    }
    report = await bench.evaluate([entry], device, calibrate=True, legacy=True)
    assert attempts == [device, None]
    assert report["files"][0]["decoder"] == "cpu"
    assert report["metrics"]["credits_intro_skipper"]["correct"] == 1
    assert report["metrics"]["credits_all"]["predicted"] == 0


def test_parity_requires_identical_bounds_and_explicit_empty_results():
    reference = {"files": [{"path": "ep", "intro_all": {"bounds": []}, "credits_all": {"bounds": [[100, 200]]}}]}
    actual = {"files": [{"path": "ep", "credits_all": {"bounds": [(100, 200)]}, "intro_all": {"bounds": []}}]}
    assert bench.parity(reference, actual)["identical"] == 2
    del actual["files"][0]["intro_all"]
    actual["files"][0]["credits_all"]["bounds"] = [(101, 200)]
    assert bench.parity(reference, actual)["identical"] == 0


def test_interrupted_roll_is_scored_per_proposal_and_bridging_is_unsafe():
    expected = [[1000, 8000], [12000, 20000]]
    result = bench.score(expected, [(1000, 8000), (12000, 16000), (16000, 20000)])
    assert result["correct"] == 1
    assert result["fragments"] == 1
    assert result["unsafe"] == 0
    assert bench.summary([result])["duration_coverage"] == 1
    result = bench.score(expected, [(1000, 8000), (7000, 20000)])
    assert [p["outside_ms"] for p in result["proposals"]] == [0, 4000]
    assert result["unsafe"] == 1
    assert result["correct"] == 1
    assert result["covered_ms"] == 15000
