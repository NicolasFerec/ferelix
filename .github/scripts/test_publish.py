import os
import subprocess
import unittest
from pathlib import Path


class PublishTests(unittest.TestCase):
    def publish(self, product="server", prerelease=False, docker_exit=0):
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
                "DIGEST": "sha256:abc",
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
        self.assertEqual(promote, "docker buildx imagetools create -t server:latest server@sha256:abc")
        self.assertEqual(publish, "gh release edit server/v1.0.0 --draft=false --latest")

    def test_failed_promotion_leaves_draft(self):
        self.assertEqual(self.publish(docker_exit=1), self.publish()[:2])

    def test_no_promotion_for_preview_or_android(self):
        (preview,) = self.publish(prerelease=True)
        self.assertTrue(preview.endswith("--prerelease"))
        (android,) = self.publish(product="android-tv")
        self.assertNotIn("--draft", android)
        self.assertTrue(android.endswith("--latest=false"))
