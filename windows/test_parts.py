"""Release planning tests using the same marker layout as the Inno installer."""
import tempfile
import unittest
from pathlib import Path

from parts import split


class PartsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.exe = Path(folder.name) / "Ferelix-Server-1.0.0-beta.2-win-x64.exe"
        self.exe.write_bytes(b"setup" + b"".join(
            f"Ferelix-block-v1:{name}:15882c610dab".encode()
            for name in ("ffmpeg", "python", "dotnet", "app")
        ))
        self.initial = list(split(self.exe))
        self.release = dict(tag_name="server/v1.0.0-beta.1", draft=False, prerelease=True, assets=[
            dict(name=f"windows-x64-{i}.bin", size=p["size"], digest="sha256:" + p["sha256"], state="uploaded")
            for i, p in enumerate(self.initial)
        ])

    def test_only_publish_changed_components(self):
        self.release["assets"][2]["digest"] = None
        parts = list(split(self.exe, [self.release]))
        self.assertEqual([p.get("source") for p in parts], [None, "1.0.0-beta.1", None, "1.0.0-beta.1", None])
        for i, part in enumerate(parts):
            self.assertEqual((self.exe.parent / f"windows-x64-{i}.bin").exists(), "source" not in part)

    def test_exclude_unusable_releases(self):
        for changes in (dict(draft=True), dict(prerelease=False), dict(tag_name="server/v1.0.0-beta.2"),
                        dict(tag_name="server/v1.0.0", prerelease=False), dict(tag_name="android-tv/v1.0.0-beta.1")):
            self.assertEqual(list(split(self.exe, [self.release | changes])), self.initial)

    def test_stable_requires_exact_arch_size_and_digest(self):
        stable = self.exe.rename(self.exe.with_name("Ferelix-Server-1.1.0-win-x64.exe"))
        self.assertEqual(list(split(stable, [self.release])), self.initial)
        self.release.update(prerelease=False, tag_name="server/v1.0.0")
        self.assertEqual(list(split(stable, [self.release]))[1]["source"], "1.0.0")
        assets = self.release["assets"]
        assets[1]["name"] = "windows-arm64-1.bin"
        assets[2]["size"] += 1
        assets[3]["digest"] = "sha256:" + "0" * 64
        self.assertEqual(list(split(stable, [self.release])), self.initial)


if __name__ == "__main__":
    unittest.main()
