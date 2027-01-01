import subprocess
import tempfile
import unittest
from contextlib import chdir

from pathlib import Path

from google_play import prepare_internal
from release import build_code, git, plan, resolve_version


class SharedVersionTests(unittest.TestCase):
    def git(self, *args):
        subprocess.run(["git", *args], check=True, capture_output=True)

    def commit(self):
        self.git("commit", "--allow-empty", "-m", "change")

    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.git("init")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.org")
        self.git("config", "commit.gpgsign", "false")
        self.commit()
        self.git("tag", "server/v0.1.0-alpha.9")
        self.git("tag", "android/v0.1.0-alpha.14")

    def publish(self, product, expected, request="0.1.0-alpha"):
        version = resolve_version(product, request)
        self.assertEqual(version, expected)
        # Publication rechecks the exact version used by the build jobs.
        self.assertEqual(resolve_version(product, version), version)
        outputs, _ = plan(product, version, channel="preview")
        self.git("tag", outputs["tag"])
        return outputs

    def test_later_push_does_not_change_requested_build(self):
        android = Path("clients/android")
        android.mkdir(parents=True)
        source = android / "app"
        source.write_text("first")
        self.git("add", ".")
        self.commit()
        commit = git("rev-parse", "HEAD")
        expected = build_code(internal=True)
        source.write_text("second")
        extra = android / "new"
        extra.touch()
        self.git("add", ".")
        self.commit()
        self.assertEqual(prepare_internal(commit), expected)
        self.assertEqual(source.read_text(), "first")
        self.assertFalse(extra.exists())

    def test_coordinated_and_independent_builds(self):
        self.publish("server", "0.1.0-alpha.15")
        dev = build_code(internal=True)
        self.assertGreater(dev, 100018)
        official = self.publish("android", "0.1.0-alpha.15")["code"]
        self.assertGreater(official, dev)
        self.assertGreater(build_code(), official)
        self.commit()
        self.assertGreater(build_code(internal=True), official)
        self.publish("android", "0.1.0-alpha.16")
        self.commit()
        self.publish("server", "0.1.0-alpha.17")
        self.commit()
        self.publish("android", "0.1.0-alpha.18")
        self.publish("server", "0.1.0-alpha.18")

    def test_rejects_manual_gaps_old_numbers_and_stale_builds(self):
        for number in [10, 14, 16]:
            with self.assertRaises(ValueError):
                resolve_version("server", f"0.1.0-alpha.{number}")
        self.publish("android", "0.1.0-alpha.15")
        self.commit()
        with self.assertRaises(ValueError):
            resolve_version("server", "0.1.0-alpha.15")

    def test_new_phase_and_stable_pair(self):
        self.publish("android", "0.1.0-beta.1", "0.1.0-beta")
        with self.assertRaises(ValueError):
            resolve_version("server", "0.1.0-alpha")
        self.publish("server", "0.1.0", "0.1.0")
        self.publish("android", "0.1.0", "0.1.0")
        self.commit()
        with self.assertRaises(ValueError):
            resolve_version("android", "0.1.0")
        self.publish("server", "0.1.1-alpha.1", "0.1.1-alpha")
