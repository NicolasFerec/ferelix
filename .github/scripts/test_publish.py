import os
import subprocess
import unittest
from pathlib import Path


class PublishTests(unittest.TestCase):
    def publish(self, product="server", prerelease=False, docker_exit=0, digest="sha256:abc"):
        # Exercise the actual publication sequence without touching GHCR or GitHub.
        result = subprocess.run(
            [
                "bash",
                "-c",
                """
                gh() { echo "gh $*"; }
                docker() { echo "docker $*"; return "$DOCKER_EXIT"; }
                source ./publish.sh asset.zip
            """,
            ],
            cwd=Path(__file__).parent,
            env={
                "PATH": os.environ["PATH"],
                "PRODUCT": product,
                "PRERELEASE": str(prerelease).lower(),
                "TAG": f"{product}/v1.0.0",
                "TITLE": "Release",
                "GITHUB_SHA": "abc",
                "IMAGE": "server",
                "DIGEST": digest,
                "DOCKER_EXIT": str(docker_exit),
            },
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, docker_exit, result.stderr)
        return result.stdout.splitlines()

    def test_promote_before_publishing(self):
        draft, promote, publish = self.publish()
        self.assertTrue(draft.startswith("gh release create server/v1.0.0 "))
        self.assertIn("asset.zip --draft", draft)
        self.assertEqual(promote, "docker buildx imagetools create -t server:latest -t server:preview server@sha256:abc")
        self.assertEqual(publish, "gh release edit server/v1.0.0 --draft=false --latest")

    def test_failed_promotion_leaves_draft(self):
        self.assertEqual(self.publish(docker_exit=1), self.publish()[:2])

    def test_preview_follows_published_server_prereleases(self):
        release, promote = self.publish(prerelease=True)
        self.assertTrue(release.endswith("--prerelease"))
        self.assertEqual(promote, "docker buildx imagetools create -t server:preview server@sha256:abc")

    def test_native_only_preview_skips_docker(self):
        (release,) = self.publish(prerelease=True, digest="")
        self.assertTrue(release.endswith("--prerelease"))

    def test_android_never_promotes_docker(self):
        (preview,) = self.publish(product="android", prerelease=True)
        self.assertTrue(preview.endswith("--latest=false --prerelease"))
        (android,) = self.publish(product="android")
        self.assertNotIn("--draft", android)
        self.assertTrue(android.endswith("--latest=false"))
