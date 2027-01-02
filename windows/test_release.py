"""Portable regression tests for the Windows updater (no network or signing secrets)."""

import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError

from ferelix_host.release import (
    MARKERS,
    InstallerParts,
    is_upgrade,
    match_release,
    requires_authenticode,
    valid,
)


def block(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


class ReleaseTests(unittest.TestCase):
    def test_preview_survives_stable_install(self):
        old = {"version": "1.0.0-rc.1", "sequence": 1}
        stable = {"version": "1.0.0", "sequence": 2}
        upcoming = {"version": "1.0.1-alpha.1", "sequence": 3}
        self.assertTrue(is_upgrade(old, stable))
        self.assertFalse(is_upgrade(stable, upcoming))
        self.assertTrue(is_upgrade(dict(stable, preview=True), upcoming))
        self.assertFalse(is_upgrade(dict(stable, preview=True), old))

    def test_channels(self):
        for current, preview, versions in [
            ("1.0.0", False, ["1.1.0"]),
            ("1.1.0-alpha.9", True, ["1.1.0-alpha.10", "1.1.0-beta.1", "1.1.0-rc.1"]),
        ]:
            build = {"version": current, "sequence": 42}
            for version in versions:
                tag = "server/v" + version
                self.assertEqual(match_release(tag, preview, preview), version)
                self.assertIsNone(match_release(tag, not preview, preview))
                self.assertEqual(match_release(tag, preview, True), version)
                if preview:
                    self.assertIsNone(match_release(tag, preview, False))
                self.assertFalse(
                    is_upgrade(build, {"version": version, "sequence": 41})
                )
                self.assertTrue(is_upgrade(build, {"version": version, "sequence": 42}))
            self.assertFalse(is_upgrade(build, {"version": current, "sequence": 43}))
        for suffix in ["dev.1", "alpha.0", "beta.01", "rc.1+build", "alpha.1/other"]:
            self.assertIsNone(
                match_release("server/v1.1.0-" + suffix, True, True)
            )
        self.assertIsNone(match_release("android-tv/v1.2.0", False, False))
        self.assertFalse(
            is_upgrade({"version": "1.0.0"}, {"version": "0.9.0", "sequence": 44})
        )

    def test_authenticode_requires_explicit_opt_out_on_both_sides(self):
        unsigned = {"authenticode": False}
        self.assertFalse(requires_authenticode(unsigned, unsigned))
        for signed in [{}, {"authenticode": True}, {"authenticode": None}]:
            self.assertTrue(requires_authenticode(signed, unsigned))
            self.assertTrue(requires_authenticode(unsigned, signed))


class BlockTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cache = Path(folder.name, "base.bin")
        self.target = Path(folder.name, "setup.exe")
        self.blocks = [b"x" * (128 * 1024 - 7), *MARKERS]
        self.data = b"".join(self.blocks)
        self.info = {
            **block(self.data),
            "file": "setup.exe",
            "parts": list(map(block, self.blocks)),
        }
        self.info["parts"][2]["source"] = "1.0.0"

    def test_missing_or_unusable_cache(self):
        for content in [None, b"", b"incomplete"]:
            if content is not None:
                self.cache.write_bytes(content)
            plan = InstallerParts(self.cache, self.info, "x64")
            self.assertEqual(plan.transfer_size, len(self.data))
            plan.assemble(self.target, lambda name, source: io.BytesIO(self.data))
            self.assertTrue(valid(self.target, self.info))

    def test_patch_and_corruption(self):
        self.cache.write_bytes(self.data.replace(MARKERS[2], b"old" + MARKERS[2]))
        plan = InstallerParts(self.cache, self.info, "arm64")
        self.assertEqual(plan.transfer_size, len(self.blocks[2]))

        def fetch(name, source):
            self.assertEqual((name, source), ("windows-arm64-2.bin", "1.0.0"))
            return io.BytesIO(self.blocks[2])

        plan.assemble(self.target, fetch)
        self.assertTrue(valid(self.target, self.info))
        for bad in [b"", bytes(plan.transfer_size), self.blocks[2] + b"!"]:
            with self.assertRaises(ValueError):
                plan.assemble(
                    self.target, lambda name, source, payload=bad: io.BytesIO(payload)
                )

        def retired(name, source):
            if source:
                raise HTTPError(name, 410, "gone", {}, None)
            self.assertEqual(name, self.info["file"])
            return io.BytesIO(self.data)

        plan.assemble(self.target, retired)
        self.assertTrue(valid(self.target, self.info))

    def test_malformed_recipe(self):
        self.cache.write_bytes(self.data)
        self.info["parts"].pop()
        with self.assertRaises(ValueError):
            InstallerParts(self.cache, self.info, "x64")


if __name__ == "__main__":
    unittest.main()
