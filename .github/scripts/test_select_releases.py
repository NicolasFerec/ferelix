import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

from select_releases import baseline, select


class SelectionTests(unittest.TestCase):
    def git(self, *args):
        subprocess.run(["git", *args], check=True, capture_output=True)

    def change(self, name):
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("changed")
        self.git("add", ".")
        self.git("commit", "-m", "change " + name)

    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.git("init")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.org")
        self.git("config", "commit.gpgsign", "false")
        self.change("README.md")
        self.releases = []
        for product in ("server", "android", "desktop", "tizen"):
            tag = f"{product}/v0.1.0-alpha.16"
            self.git("tag", tag)
            self.releases.append((tag, True))

    def products(self):
        return {p["product"]: p["version"] for p in select("changed", "preview", self.releases)}

    def test_selects_shared_web_consumers_and_ignores_tests(self):
        for path in ["clients/android/README.md", "clients/android/app/src/test/Test.kt",
                     "clients/web/tests/player.ts", "clients/desktop/tests/direct.mjs",
                     "clients/desktop/windows-probe/report.py", "clients/desktop/capture.mjs", "server/tests/test.py"]:
            self.change(path)
        self.assertEqual(self.products(), {})
        self.change("clients/web/src/tv/player.ts")
        self.assertEqual(self.products(), {"server": "0.1.0-alpha.17", "desktop": "0.1.0-alpha.17", "tizen": "0.1.0-alpha.17"})

    def test_independent_changes_and_first_publication(self):
        self.change("clients/android/app/src/main/Player.kt")
        self.assertEqual(self.products(), {"android": "0.1.0-alpha.17"})
        self.releases.pop()
        self.git("tag", "-d", "tizen/v0.1.0-alpha.16")
        self.change("server/app/main.py")
        self.assertEqual(self.products(), {"server": "0.1.0-alpha.17", "android": "0.1.0-alpha.17", "tizen": "0.1.0-alpha.1"})

    def test_preview_does_not_consume_stable_changes(self):
        self.git("tag", "v0.1.0-alpha.15")
        self.releases.append(("v0.1.0-alpha.15", False))
        self.change("windows/setup.iss")
        self.git("tag", "server/v0.1.0-alpha.17")
        self.releases.append(("server/v0.1.0-alpha.17", True))
        self.assertEqual(self.products(), {})
        stable = select("changed", "stable", self.releases)
        self.assertIn(dict(product="server", version="0.1.0", previous="v0.1.0-alpha.15"), stable)
        self.assertEqual(baseline("tizen", "stable", self.releases), "")

    def test_rollover_and_channel_validation(self):
        self.git("tag", "server/v0.1.0-alpha.30")
        self.change("server/app/main.py")
        self.assertEqual(self.products(), {"server": "0.1.0-beta.1"})
        with self.assertRaisesRegex(ValueError, "channel"):
            select("server", "stable", self.releases, "0.1.0-beta")
        with self.assertRaisesRegex(ValueError, "channel"):
            select("server", "preview", self.releases, "0.1.0")

    def test_retry_after_partial_stable_release(self):
        self.change("clients/android/app/build.gradle.kts")
        self.git("tag", "server/v0.1.0")
        self.releases.append(("server/v0.1.0", False))
        self.assertEqual(select("android", "stable", self.releases)[0]["version"], "0.1.0")

    def test_stable_is_also_the_preview_baseline(self):
        self.change("server/app/main.py")
        self.git("tag", "server/v0.1.0")
        self.releases.append(("server/v0.1.0", False))
        self.assertEqual(self.products(), {})
        self.change("docker/Dockerfile")
        self.assertEqual(self.products(), {"server": "0.1.1-alpha.1"})

    def test_shared_linux_installer_affects_both_products(self):
        self.change("linux/installer/show-progress")
        self.assertEqual(set(self.products()), {"desktop", "server"})

    def test_desktop_does_not_publish_server(self):
        self.change("clients/desktop/src-tauri/src/main.rs")
        self.assertEqual(self.products(), {"desktop": "0.1.0-alpha.17"})

    def test_new_patch_after_stable(self):
        self.git("tag", "server/v0.1.0")
        self.releases.append(("server/v0.1.0", False))
        self.change("docker/Dockerfile")
        self.assertEqual(self.products(), {"server": "0.1.1-alpha.1"})
        self.assertEqual(select("server", "stable", self.releases)[0]["version"], "0.1.1")
