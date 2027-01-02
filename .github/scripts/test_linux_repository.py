import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PUBLISH = Path(__file__).resolve().parents[2] / "linux/repository/publish.sh"


class LinuxRepositoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q", "-b", "main")
        self.git("init", "--bare", "-q", "remote.git")
        self.git("remote", "add", "origin", str(self.root / "remote.git"))
        self.indexes = self.root / "indexes"
        self.write("keys/ferelix.asc")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def write(self, name):
        path = self.indexes / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("test data")

    def prepare(self, channel):
        self.write(f"parts/{channel}/x86_64/server/Packages")
        for arch in ("amd64", "arm64"):
            self.write(f"apt/{channel}/{arch}/InRelease")
        for arch in ("x86_64", "aarch64"):
            self.write(f"rpm/{channel}/{arch}/repodata/repomd.xml.asc")

    def publish(self, version, success=True, previous=0, stamp=1, channel="preview", **extra):
        (self.indexes / f"{channel}.json").write_text(
            json.dumps({"channel": channel, "server": version, "previous": previous, "stamp": stamp, **extra})
        )
        result = subprocess.run([PUBLISH, version, channel], cwd=self.root, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_desktop_channels_preserve_server_and_each_other(self):
        self.prepare("preview")
        self.publish("1.0.0-alpha.1")
        script = PUBLISH.parents[2] / "clients/desktop/publish-indexes.sh"
        for version in ("1.0.0", "1.0.1-alpha.1"):
            for name in ("apt/desktop/amd64/InRelease", "rpm/desktop/aarch64/repodata/repomd.xml.asc"):
                self.write(name)
                (self.indexes / name).write_text(version)
            result = subprocess.run(
                ["bash", script], cwd=self.root, env=dict(os.environ, VERSION=version, TMPDIR=str(self.root)),
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
        self.publish("1.0.0-alpha.2", previous=1, stamp=2)

        def read(path):
            return self.git("--git-dir=remote.git", "show", f"linux-repository:{path}")

        self.assertEqual(read("preview.version"), "1.0.0-alpha.2")
        for channel, expected in (("stable", "1.0.0"), ("preview", "1.0.1-alpha.1")):
            self.assertEqual(read(f"apt/desktop/{channel}/amd64/InRelease"), expected)
            self.assertEqual(read(f"rpm/desktop/{channel}/aarch64/repodata/repomd.xml.asc"), expected)

    def test_latest_guard_requires_matching_public_and_server_tags(self):
        gh = self.root / "gh"
        gh.write_text("""#!/bin/bash
case "$2" in
    */releases/latest) echo "$LATEST" ;;
    */commits/server/*) echo "$SERVER" ;;
    */commits/v*) echo "$PUBLIC" ;;
    *) exit 1 ;;
esac
""")
        gh.chmod(0o755)
        release = {"tag_name": "v0.1.0-alpha.15", "draft": False, "prerelease": False}
        for change, public, allowed in [
            ({}, "a", True),
            ({}, "b", False),
            ({"tag_name": "v0.1.0-alpha.16"}, "a", False),
            ({"prerelease": True}, "a", False),
            ({"immutable": True}, "a", False),
        ]:
            env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}", GITHUB_REPOSITORY="test/repo",
                       LATEST=json.dumps(release | change), SERVER="a" * 40, PUBLIC=public * 40)
            result = subprocess.run([PUBLISH.with_name("check-latest.sh"), "0.1.0-alpha.15"], env=env)
            self.assertEqual(result.returncode == 0, allowed)

    def test_same_alpha_can_be_published_on_both_channels(self):
        for channel in ("preview", "stable"):
            self.prepare(channel)
            self.publish("0.1.0-alpha.15", channel=channel)
        self.publish("0.1.0-alpha.16", previous=1, stamp=2)
        self.assertEqual(self.git("show", "origin/linux-repository:stable.version"), "0.1.0-alpha.15")

    def test_stable_replaces_both_indexes_and_preview_can_advance(self):
        self.prepare("preview")
        self.publish("0.1.0-alpha.3")
        self.prepare("stable")
        self.publish("0.1.0", channel="stable", stamp=2, preview_previous=1)
        for channel in ("stable", "preview"):
            state = json.loads(self.git("show", f"origin/linux-repository:{channel}.json"))
            self.assertEqual((state["server"], state["channel"]), ("0.1.0", channel))
        self.publish("0.1.1-alpha.1", previous=2, stamp=3)
        self.assertEqual(self.git("show", "origin/linux-repository:stable.version"), "0.1.0")
        self.publish("0.1.1", channel="stable", stamp=4, previous=2, preview_previous=2, success=False)
        self.assertEqual(self.git("show", "origin/linux-repository:stable.version"), "0.1.0")

    def test_channels_preserved_without_changing_checkout(self):
        self.prepare("preview")
        self.publish("0.1.0-alpha.3")
        self.prepare("stable")
        self.publish("0.1.0", channel="stable")
        for channel, version in (("stable", "0.1.0"), ("preview", "0.1.0-alpha.3")):
            self.assertEqual(self.git("show", f"origin/linux-repository:{channel}.version"), version)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.git("ls-files"), "")

    def test_missing_signature_or_embedded_binary_blocks_push(self):
        self.prepare("preview")
        self.publish("0.1.0", success=False, channel="stable")
        self.write("rpm/preview/aarch64/unexpected.rpm")
        self.publish("0.1.0-alpha.3", success=False)
        self.assertEqual(self.git("ls-remote", "--heads", "origin"), "")

    @unittest.skipUnless(shutil.which("dpkg"), "Release runners compare Debian versions")
    def test_previous_run_cannot_roll_back_index(self):
        self.prepare("preview")
        self.publish("0.1.0-alpha.10")
        self.publish("0.1.0-alpha.9", success=False, previous=1, stamp=2)
        self.assertEqual(self.git("show", "origin/linux-repository:preview.version"), "0.1.0-alpha.10")

    def test_stale_component_publish_is_rejected(self):
        self.prepare("preview")
        self.publish("0.1.0-alpha.3")
        self.publish("0.1.0-alpha.3", previous=1, stamp=2)
        self.publish("0.1.0-alpha.3", previous=1, stamp=3, success=False)
