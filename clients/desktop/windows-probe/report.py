"""Render a comparison from one machine's measure.ps1 output using Python 3."""

import csv
import json
import statistics
import sys
from pathlib import Path


def resource_stats(rows, phase):
    # Compare only adjacent samples with the same processes. CPU counters reset
    # when a WebView2 utility process exits or starts.
    points = [row for row in rows if row["phase"] == phase]
    if not points:
        return None
    start = int(points[0]["ms"])
    points = [row for row in points if int(row["ms"]) - start >= 1000 and "-" in row["ids"]]
    seconds = cpu = 0
    for a, b in zip(points, points[1:]):
        if set(a["ids"].split("-")) != set(b["ids"].split("-")):
            continue
        elapsed = (int(b["ms"]) - int(a["ms"])) / 1000
        delta = float(b["cpuSeconds"]) - float(a["cpuSeconds"])
        if 0 < elapsed < 1.5 and delta >= 0:
            seconds += elapsed
            cpu += delta
    if seconds < 1.5:
        return None
    private = statistics.median(float(p["privateBytes"]) for p in points) / 2**20
    return f"{private:.1f} MiB private commit, {100 * cpu / seconds:.1f}% core over {seconds:.1f}s"


def records(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.startswith("{")]
    by_name = {row["file"]: row for row in rows}
    if len(by_name) != 11 or len(rows) != len(by_name):
        raise ValueError(f"Incomplete or duplicate results in {path}")
    return by_name


def report(folder):
    samples = records(folder / "samples.jsonl")
    engines = {k: records(folder / f"{k}.jsonl") for k in ("windows", "mpv", "software")}
    if any(samples.keys() != rows.keys() for rows in engines.values()):
        raise ValueError("File sets differ")
    print("| Signal | MF video | MF audio | MediaPlayer frames | mpv D3D11 | mpv software |")
    print("| --- | --- | --- | --- | --- | --- |")
    for name, row in sorted(samples.items()):
        results = [None if row[k] == "timeout" else isinstance(row[k], int) and row[k] > 0 for k in ("video", "audio")]
        results += [rows[name]["ok"] for rows in engines.values()]
        print("|", name, "|", " | ".join("timeout" if flag is None else "yes" if flag else "no" for flag in results), "|")
    print()
    for engine, results in engines.items():
        with (folder / f"{engine}.csv").open(encoding="utf-8-sig") as file:
            rows = list(csv.DictReader(file))
        for phase in ("idle", "baseline.mp4", "hdr10.mkv"):
            if phase != "idle" and not results[phase]["ok"]:
                continue
            print(f"- {engine} {phase} — {resource_stats(rows, phase) or 'insufficient samples'}")


if __name__ == "__main__":
    report(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("reports"))
