"""Regression tests for illustrated-credit frame selection."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from app.services.segments.credits.analyze import keyframes


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg needed for the sampler")
class SamplingTests(unittest.TestCase):
    def test_prefilter_preserves_pictures_and_timestamps(self):
        def samples(path, end, optimized):
            result = []
            for t, frame in keyframes(path, 1.123, 96, "ffmpeg", stop=end, illustrated=optimized):
                if not result or t - result[-1][0] >= 1.4:
                    result.append((t, frame.tobytes()))
            return result

        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "grid.mkv"
            # At 30 fps every third selected frame can land exactly
            # 1.4 s later. Rounding then affects Python's decision.
            for rate in ("24000/1001", "30"):
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-loglevel",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        f"testsrc2=s=96x54:r={rate}",
                        "-t",
                        "32",
                        "-c:v",
                        "ffv1",
                        str(path),
                    ],
                    check=True,
                )
                for end in (30, 125):
                    with self.subTest(rate=rate, end=end):
                        expected = samples(path, end, False)
                        actual = samples(path, end, True)
                        self.assertGreater(len(expected), 10)
                        self.assertEqual([x[0] for x in actual], [x[0] for x in expected])
                        for (_, frame), (_, original) in zip(actual, expected, strict=True):
                            self.assertTrue(frame == original)
