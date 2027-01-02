import json
import tempfile
import unittest
from pathlib import Path

from report import records, resource_stats


class MeasurementTests(unittest.TestCase):
    def test_excludes_startup_and_process_turnover(self):
        rows = [
            dict(phase="idle", ms=ms, ids=ids, cpuSeconds=cpu, privateBytes=private * 2**20)
            for ms, ids, cpu, private in [
                (0, "1-2", 0, 900),
                (1000, "1-2", 1, 120),
                (2000, "1-2", 1.1, 120),
                (2500, "1-3", 0.1, 100),
                (3500, "1-3", 0.2, 100),
            ]
        ]
        self.assertEqual(resource_stats(rows, "idle"), "110.0 MiB private commit, 10.0% core over 2.0s")
        self.assertIsNone(resource_stats(rows[:3], "idle"))
        self.assertIsNone(resource_stats([dict(row, ids="1") for row in rows], "idle"))

    def test_rejects_duplicate_signal(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "samples.jsonl"
            path.write_text("\n".join(json.dumps({"file": str(n)}) for n in [*range(11), 0]))
            with self.assertRaises(ValueError):
                records(path)


if __name__ == "__main__":
    unittest.main()
