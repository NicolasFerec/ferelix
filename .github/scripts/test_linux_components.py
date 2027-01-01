"""Regression cases for daily Linux component releases."""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

LINUX = Path(__file__).resolve().parents[2] / "linux"
spec = importlib.util.spec_from_file_location("linux_plan", LINUX / "plan.py")
plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan)
POLICY = json.loads((LINUX / "components.json").read_text())


def release(version):
    repo = POLICY["ffmpeg"]["repository"]
    return {
        "tag_name": f"v{version}",
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": f"jellyfin-ffmpeg_{version}_portable_linux{suffix}-gpl.tar.xz",
                "browser_download_url": f"https://github.com/{repo}/releases/download/v{version}/{suffix}",
                "digest": "sha256:" + "a" * 64,
            }
            for suffix in ("64", "arm64")
        ],
    }


class ComponentTests(unittest.TestCase):
    def test_select_latest_complete_patch_with_matching_series(self):
        partial = release("7.1.7-1")
        partial["assets"].pop()
        candidates = [
            release("8.1.3-2"),
            dict(release("7.1.9-1"), prerelease=True),
            dict(release("7.1.8-1"), draft=True),
            partial,
            release("7.1.5-10"),
            release("7.1.5-2"),
        ]
        with patch.object(plan, "gh", return_value=candidates):
            chosen = plan.upstream("ffmpeg", POLICY["ffmpeg"], "")
        self.assertEqual(chosen["version"], "7.1.5-10")

    def test_missing_digest_fails_closed(self):
        candidate = release("7.1.5-1")
        candidate["assets"][0]["digest"] = None
        with patch.object(plan, "gh", return_value=[candidate]), self.assertRaises(ValueError):
            plan.upstream("ffmpeg", POLICY["ffmpeg"], "")

    def test_reuse_and_reject_replacement_or_downgrade(self):
        current = {"version": "3.15.3+20261215", "assets": {}, "requirements": "first"}
        previous = plan.revision(None, current, 10)
        self.assertEqual(plan.revision(previous, current, 20)["revision"], 10)
        self.assertEqual(plan.revision(previous, dict(current, requirements="second"), 20)["revision"], 20)
        for override in ({"assets": {"arm64": "changed"}}, {"version": "3.15.2+20261215"}):
            with self.assertRaises(ValueError):
                plan.revision(previous, dict(current, **override), 20)

    def test_server_release_reuses_both_components_until_an_input_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            output = cache / "outputs"
            with (
                patch.object(plan, "CACHE", cache),
                patch.dict(os.environ, GITHUB_OUTPUT=str(output)),
                patch.object(plan, "published", return_value={}) as published,
                patch.object(plan, "upstream", side_effect=lambda *_: {"version": "1.0", "assets": {}}),
                patch.object(plan, "requirements", side_effect=["lock", "lock", "new-lock"]),
                patch.object(plan.time, "time", side_effect=[100, 200, 300]),
            ):
                for server, expected in (("1.0.0", 100), ("1.0.1", 100), ("1.0.2", 300)):
                    with patch.object(plan.sys, "argv", ["plan.py", server, "stable"]):
                        plan.main()
                    current = json.loads((cache / "plan.json").read_text())
                    self.assertEqual(current["ffmpeg"]["revision"], 100)
                    self.assertEqual(current["runtime"]["revision"], expected)
                    published.return_value = current

    def test_stable_rebuilds_an_older_dependency_before_mirroring(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            channels = {}
            with (
                patch.object(plan, "CACHE", cache),
                patch.dict(os.environ, GITHUB_OUTPUT=str(cache / "outputs"), PROMOTE="false"),
                patch.object(plan.sys, "argv", ["plan.py", "1.0.0", "stable"]),
                patch.object(plan, "published", side_effect=lambda name: channels.get(name, {})),
                patch.object(plan, "upstream", side_effect=lambda *_: {"version": "1.0", "assets": {}}),
                patch.object(plan, "requirements", return_value="lock"),
                patch.object(plan.time, "time", side_effect=[100, 300]),
            ):
                plan.main()
                old = json.loads((cache / "plan.json").read_text())
                channels["stable"] = old
                channels["preview"] = dict(old, stamp=200, runtime=dict(old["runtime"], revision=200))
                plan.main()
                current = json.loads((cache / "plan.json").read_text())
                self.assertEqual(current["previous"], 100)
                self.assertEqual(current["preview_previous"], 200)
                self.assertEqual(current["runtime"]["revision"], 300)
                self.assertEqual(current["ffmpeg"]["revision"], 100)

    def test_promotion_pins_matching_snapshot_and_preserves_packages(self):
        manifest = {
            "server": "0.1.0-alpha.15", "stamp": 30, "maintenance": True,
            "runtime": {"revision": 20}, "ffmpeg": {"revision": 10},
            "hashes": {"server.deb": "abc"},
        }
        newer = dict(manifest, server="0.1.0-alpha.16")
        with (
            patch.object(plan.subprocess, "run"),
            patch.object(plan.subprocess, "check_output", side_effect=[
                "new\nold\n", json.dumps(newer), json.dumps(manifest),
            ]),
            patch.object(plan.time, "time", return_value=40),
        ):
            result = plan.promotion_plan(manifest["server"], {})
        self.assertEqual(result["promotion"], "old")
        self.assertEqual(result["channel"], "stable")
        self.assertEqual(result["server_channel"], "preview")
        self.assertFalse(result["maintenance"])
        self.assertEqual(result["previous"], 0)
        self.assertEqual(result["stamp"], 40)
        for key in ("runtime", "ffmpeg", "hashes", "server"):
            self.assertEqual(result[key], manifest[key])

    def test_promotion_rejects_missing_version_or_component_downgrade(self):
        with patch.object(plan.subprocess, "run"), patch.object(plan.subprocess, "check_output") as output:
            output.return_value = ""
            with self.assertRaisesRegex(ValueError, "No published"):
                plan.promotion_plan("0.1.0-alpha.15", {})
            source = {"server": "0.1.0-alpha.15", "runtime": {"revision": 5}}
            output.side_effect = ["commit", json.dumps(source)]
            with self.assertRaisesRegex(ValueError, "downgrade"):
                plan.promotion_plan(source["server"], {"runtime": {"revision": 6}})

    def test_stable_maintenance_keeps_promoted_server_on_stable_indexes(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            old = {
                "server": "0.1.0-alpha.15", "stamp": 30, "server_channel": "preview",
                "runtime": {"revision": 20, "version": "1", "assets": {}},
                "ffmpeg": {"revision": 10, "version": "1", "assets": {}},
            }
            with (
                patch.object(plan, "CACHE", cache),
                patch.dict(os.environ, GITHUB_OUTPUT=str(cache / "outputs"), PROMOTE="false"),
                patch.object(plan.sys, "argv", ["plan.py", "", "stable"]),
                patch.object(plan, "published", return_value=old) as published,
                patch.object(plan.subprocess, "run"),
                patch.object(plan, "upstream", side_effect=lambda *_: {"version": "2", "assets": {}}),
                patch.object(plan, "requirements", return_value="lock"),
            ):
                plan.main()
            published.assert_called_once_with("stable")
            state = json.loads((cache / "plan.json").read_text())
            self.assertEqual(state["channel"], "stable")
            self.assertEqual(state["server_channel"], "preview")
            self.assertTrue(state["maintenance"])
            self.assertNotIn("promotion", state)

    def test_release_contains_only_changed_components(self):
        with tempfile.TemporaryDirectory() as tmp:
            packages = Path(tmp, "packages")
            packages.mkdir()
            for stamp, expected in ((11, "ffmpeg"), (12, "runtime"), (13, None)):
                state = {"stamp": stamp, "runtime": {"revision": 12}, "ffmpeg": {"revision": 11}}
                (packages / "plan.json").write_text(json.dumps(state))
                result = subprocess.check_output(
                    [
                        "bash",
                        "-c",
                        'gh() { if [[ $2 == view ]]; then return 1; fi; echo "$@"; }; source "$1"',
                        "test",
                        LINUX / "repository/components.sh",
                    ],
                    cwd=tmp,
                    env=dict(os.environ, GITHUB_SHA="test"),
                    text=True,
                )
                if not expected:
                    self.assertEqual(result, "")
                    continue
                self.assertIn(f"release create linux/v{stamp}", result)
                self.assertNotIn("ferelix-server", result)
                self.assertNotIn("ferelix-" + ("runtime" if expected == "ffmpeg" else "ffmpeg"), result)
                for arch in ("arm64", "x86_64"):
                    for ext in ("deb", "rpm"):
                        self.assertIn(f"ferelix-{expected}-{stamp}-{arch}.{ext}", result)
