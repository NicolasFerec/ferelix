import subprocess
import tempfile
import unittest
from contextlib import chdir

from release import plan, resolve_version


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
        outputs, _ = plan(product, version, channel="preview" if "-" in version else "stable")
        self.git("tag", outputs["tag"])
        return outputs

    def test_coordinated_and_independent_builds(self):
        self.publish("server", "0.1.0-alpha.15")
        self.assertEqual(self.publish("android", "0.1.0-alpha.15")["code"], 100017)
        self.commit()
        self.publish("android", "0.1.0-alpha.16")
        self.commit()
        self.publish("server", "0.1.0-alpha.17")
        self.commit()
        self.publish("android", "0.1.0-alpha.18")
        self.publish("server", "0.1.0-alpha.18")

    def test_tizen_and_android_can_publish_alone_or_together(self):
        self.publish("tizen", "0.1.0-alpha.15")
        self.commit()
        self.publish("android", "0.1.0-alpha.16")
        self.commit()
        for product in ("android", "server", "tizen"):
            self.publish(product, "0.1.0-alpha.17")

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
