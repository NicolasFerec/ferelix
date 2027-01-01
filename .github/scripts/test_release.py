import unittest
from unittest.mock import patch

from release import android_code, plan, resolve_version, version_key


class ReleaseTests(unittest.TestCase):
    def test_rejects_ambiguous_or_unsafe_versions(self):
        for version in [
            "v1.0",
            "1.02.3",
            "0.1.0-beta.0",
            "1.2.3\ncode=1",
            "1.0.0+build",
        ]:
            with self.subTest(version=version), self.assertRaises(ValueError):
                version_key(version)

    @patch("release.git", return_value="")
    def test_native_only_previews(self, _):
        for linux, windows in [(False, True), (True, False), (True, True)]:
            result, _ = plan("server", "0.1.0-alpha.5", channel="preview", docker=False, linux=linux, windows=windows)
            self.assertEqual(result["prerelease"], "true")
        with self.assertRaisesRegex(ValueError, "at least one"):
            plan("server", "0.1.0-alpha.5", channel="preview", docker=False, linux=False, windows=False)
        with self.assertRaisesRegex(ValueError, "require Docker"):
            plan("server", "0.1.0", channel="stable", docker=False)

    @patch("release.git", return_value="")
    def test_publication_channel_matches_installed_updater(self, _):
        for product in ("server", "android", "tizen"):
            for version, channel in [("0.1.0-alpha.15", "preview"), ("0.1.0", "stable")]:
                result, _ = plan(product, version, channel=channel)
                self.assertEqual(result["prerelease"], str(channel == "preview").lower())
                with self.assertRaisesRegex(ValueError, "channel"):
                    plan(product, version, channel="stable" if channel == "preview" else "preview")
        with self.assertRaisesRegex(ValueError, "stable or preview"):
            plan("server", "0.1.0-alpha.15", channel="other")

    def test_android_upgrade_order(self):
        versions = [
            "0.0.0-alpha.1",
            "0.1.0-alpha.30",
            "0.1.0-beta.1",
            "0.1.0-beta.30",
            "0.1.0-rc.1",
            "0.1.0-rc.30",
            "0.1.0",
            "0.1.1-alpha.1",
            "0.2.0",
            "1.0.0",
        ]
        codes = [android_code(version_key(version)) for version in versions]
        self.assertGreater(codes[0], 1)
        self.assertEqual(codes, sorted(set(codes)))
        for version in ["1.0.0-beta.31", "1.1000.0", "1.0.1000", "21.0.0"]:
            with self.assertRaises(ValueError):
                android_code(version_key(version))

    @patch("release.git", return_value="android-tv/v0.1.0-alpha.2")
    def test_android_keeps_tv_version_history(self, git):
        with self.assertRaisesRegex(ValueError, "newer"):
            plan("android", "0.1.0-alpha.2", channel="preview")
        git.assert_called_once_with("tag", "--list", "android/v*", "android-tv/v*")

    @patch("release.git", side_effect=["", "first"])
    def test_first_android_preview(self, git):
        result, changes = plan("android", "0.1.0-alpha.1", channel="preview")
        self.assertEqual(result["prerelease"], "true")
        self.assertEqual(result["tag"], "android/v0.1.0-alpha.1")
        self.assertEqual(changes, "first")
        self.assertIn("clients/android", git.call_args.args)

    @patch("release.git", return_value="")
    def test_server_prereleases_are_not_stable(self, _):
        for suffix in ["alpha.1", "beta.2", "rc.3"]:
            with self.subTest(suffix=suffix):
                result, _ = plan("server", "1.0.0-" + suffix, channel="preview")
                self.assertEqual(result["prerelease"], "true")

    @patch("release.subprocess.run")
    @patch("release.git", side_effect=["server/v0.10.0\nserver/v0.9.0", "updates"])
    def test_server_uses_previous_server_tag_and_web(self, git, run):
        result, _ = plan("server", "1.0.0", channel="stable")
        self.assertEqual(result["prerelease"], "false")
        self.assertEqual(result["tag"], "server/v1.0.0")
        self.assertEqual(git.call_args_list[0].args, ("tag", "--list", "server/v*"))
        self.assertIn("server/v0.10.0..HEAD", git.call_args.args)
        self.assertIn("clients/web", git.call_args.args)
        self.assertIn("linux", git.call_args.args)
        self.assertNotIn("clients/android", git.call_args.args)
        run.assert_called_once()

    @patch("release.git", return_value="server/v1.0.0")
    def test_rejects_reuse_and_downgrade(self, _):
        for version in ["1.0.0", "1.0.0-rc.1", "0.9.0"]:
            with self.assertRaises(ValueError):
                plan("server", version, channel="preview")

    @patch("release.git", return_value="tizen/v0.1.0-alpha.16")
    @patch("release.subprocess.run")
    def test_tizen_preview_version(self, run, git):
        self.assertEqual(resolve_version("tizen", "0.1.0-alpha"), "0.1.0-alpha.17")
        git.assert_called_once_with("tag", "--list", "server/v*", "android/v*", "android-tv/v*", "tizen/v*")
