import hashlib
import json
import os
import tempfile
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

    def test_desktop_keeps_latest_for_server(self):
        for preview in (False, True):
            (command,) = self.publish(product="desktop", prerelease=preview)
            self.assertTrue(command.startswith("gh release create desktop/v"))
            self.assertIn("--latest=false", command)
            self.assertEqual("--prerelease" in command, preview)

    def test_android_never_promotes_docker(self):
        (preview,) = self.publish(product="android", prerelease=True)
        self.assertTrue(preview.endswith("--latest=false --prerelease"))
        (android,) = self.publish(product="android")
        self.assertNotIn("--draft", android)
        self.assertTrue(android.endswith("--latest=false"))

    def test_desktop_assets_require_both_architectures_and_verified_packages(self):
        workflow = (Path(__file__).parent.parent / "workflows/publish-product.yml").read_text()
        branch = workflow.split('elif [[ "$PRODUCT" == desktop ]]; then', 1)[1].split('elif [[', 1)[0]
        branch = branch.replace("${{ inputs.channel }}", "preview")
        script = 'VERSION=1.0.0-alpha.1; args=()\n' + branch + '\nprintf "%s\\n" "${args[@]}"'
        with tempfile.TemporaryDirectory() as directory:
            signed = Path(directory, "signed")
            packages = Path(directory, "packages")
            signed.mkdir()
            packages.mkdir()
            digest = hashlib.sha256(b"fixture").hexdigest()
            for arch in ("x64", "arm64"):
                name = f"Ferelix-Desktop-1.0.0-alpha.1-{arch}.exe"
                (signed / name).write_bytes(b"fixture")
                (signed / f"desktop-{arch}.json").write_text(json.dumps({
                    "name": name, "parts": [digest] * 4, "sha256": digest,
                }))
                (signed / f"desktop-{arch}.json.sig").write_text("fixture")
            package = packages / "installer.deb"
            package.write_bytes(b"fixture")
            (packages / "desktop-linux.sha256").write_text(f"{digest}  installer.deb\n")

            def collect():
                return subprocess.run(["bash", "-eu", "-c", script], cwd=directory, text=True, capture_output=True)

            result = collect()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("signed/desktop-arm64.json.sig", result.stdout)
            self.assertNotIn("*.bin", result.stdout)
            package.write_bytes(b"damaged")
            self.assertNotEqual(collect().returncode, 0)
            package.write_bytes(b"fixture")
            (signed / "desktop-arm64.json.sig").unlink()
            self.assertNotEqual(collect().returncode, 0)
