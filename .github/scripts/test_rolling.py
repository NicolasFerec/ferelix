import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rolling import INSTALLER, MANIFEST, TAG, digest, prepare, publish


@patch.dict(os.environ, GITHUB_RUN_ID="42")
class RollingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.version = "0.0.0-rolling.126"
        self.prefix = "ferelix-server-" + self.version
        (self.root / INSTALLER).write_bytes(b"setup")
        (self.root / (INSTALLER + ".sha256")).write_text(digest(self.root / INSTALLER))
        parts = []
        for i in range(5):
            part = self.root / f"windows-x64-{i}.bin"
            part.write_bytes(bytes([i]))
            parts.append({"sha256": digest(part)})
        (self.root / MANIFEST).write_text(
            json.dumps({
                "version": self.version,
                "revision": "abc",
                "file": INSTALLER,
                "parts": parts,
                "sha256": digest(self.root / INSTALLER),
            })
        )
        (self.root / (MANIFEST + ".sig")).write_bytes(b"signature")
        sums = []
        for ext in ("deb", "rpm"):
            path = self.root / f"{self.prefix}-x86_64.{ext}"
            path.write_text(ext)
            sums.append(f"{digest(path)}  {path.name}\n")
        (self.root / (self.prefix + "-linux.sha256")).write_text("".join(sums))

    def test_fixed_names_and_checksums(self):
        files = prepare(self.root, self.version, "abc")
        self.assertEqual(len(files), 12)
        self.assertEqual(Path(files[-1]).name, MANIFEST)
        for line in (self.root / "ferelix-server-rolling-linux.sha256").read_text().splitlines():
            checksum, name = line.split()
            self.assertEqual(checksum, digest(self.root / name))
            self.assertNotIn(self.version, name)

    def test_mixed_or_corrupt_builds_rejected(self):
        with self.assertRaises(ValueError):
            prepare(self.root, self.version, "older")
        (self.root / (self.prefix + "-x86_64.deb")).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            prepare(self.root, self.version, "abc")

    @patch("rolling.command", side_effect=["", "42", ""])
    def test_create_prerelease(self, command):
        publish(["files"], self.version, "abc")
        args = command.call_args.args
        self.assertEqual(args[:4], ("gh", "release", "create", TAG))
        self.assertIn("--latest=false", args)
        self.assertIn("--prerelease", args)

    @patch("rolling.command", side_effect=[TAG, "43"])
    def test_no_upload_on_obsolete_retry(self, command):
        publish(["files"], self.version, "abc")
        self.assertEqual(command.call_count, 2)

    @patch("rolling.command", side_effect=[TAG, "42", "", "", ""])
    def test_payload_before_manifest(self, command):
        publish(["package", "signature", MANIFEST], self.version, "abc")
        calls = command.call_args_list
        self.assertEqual(calls[2].args[-1], "package")
        self.assertEqual(calls[3].args[-2:], ("signature", MANIFEST))

    @patch("rolling.command", side_effect=["windows/rolling", "42", "", "", "", ""])
    def test_existing_windows_feed_receives_bridge_on_first_server_publish(self, command):
        files = prepare(self.root, self.version, "abc")
        publish(files, self.version, "abc")
        payload, manifest, notes = command.call_args_list[-3:]
        self.assertEqual(payload.args[3], "windows/rolling")
        self.assertIn(str(self.root / INSTALLER), payload.args)
        self.assertFalse(any("linux" in path or path.endswith((".deb", ".rpm")) for path in payload.args))
        self.assertEqual(manifest.args[-2:], tuple(files[-2:]))
        self.assertEqual(notes.args[3], "windows/rolling")
