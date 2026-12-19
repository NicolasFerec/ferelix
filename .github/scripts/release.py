"""Plan a release from local history without mutating tags or contacting GitHub."""

import os
import re
import subprocess
from pathlib import Path

PRODUCTS = {
    "server": ("Ferelix Server", ["server", "clients/web", "windows", "linux", "docker", ".dockerignore"]),
    "android": ("Ferelix Android", ["clients/android"]),
}
VERSION = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-(alpha|beta|rc)\.([1-9][0-9]*))?"
)


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def version_key(version):
    match = VERSION.fullmatch(version)
    if not match:
        raise ValueError("Expected 0.1.0 or 0.1.0-alpha.1, -beta.N, -rc.N")
    major, minor, patch, phase, number = match.groups()
    return (
        int(major),
        int(minor),
        int(patch),
        ("alpha", "beta", "rc", None).index(phase),
        int(number or 0),
    )


def android_code(key):
    # Reserve 100 increments per patch, in alpha / beta / rc / stable order.
    major, minor, patch, phase, number = key
    code = (
        ((major * 1000 + minor) * 1000 + patch) * 100 + phase * 30 + (number or 1) + 2
    )
    if minor >= 1000 or patch >= 1000 or number > 30 or code > 2_100_000_000:
        raise ValueError("Android version out of range")
    return code


def plan(product, version, *, docker=True, linux=True, windows=True):
    name, paths = PRODUCTS[product]
    key = version_key(version)
    if product == "server" and not docker:
        if key[3] == 3:
            raise ValueError("Stable server releases require Docker for latest")
        if not (linux or windows):
            raise ValueError("Select at least one server distribution")
    prefix = f"{product}/v"
    # Keep version codes monotonic across the Android TV product rename.
    patterns = [prefix + "*"]
    if product == "android":
        patterns.append("android-tv/v*")
        paths = ["clients/android-tv", *paths]
    previous = max(
        git("tag", "--list", *patterns).splitlines(),
        key=lambda tag: version_key(tag.split("/v")[1]),
        default=None,
    )
    if previous:
        if key <= version_key(previous.split("/v")[1]):
            raise ValueError(f"Version must be newer than {previous}")
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", previous, "HEAD"], check=True
        )
    commits = git(
        "log",
        "--first-parent",
        "--format=- %s (%h)",
        f"{previous}..HEAD" if previous else "HEAD",
        "--",
        *paths,
    )
    # Leave space for download instructions within GitHub's release body limit.
    changes = commits.encode()[:90000].decode(errors="ignore")
    if changes != commits:
        changes = changes.rpartition("\n")[0] + "\n- …"
    return {
        "tag": prefix + version,
        "title": f"{name} v{version}",
        "prerelease": "true" if key[3] != 3 else "false",
        "code": android_code(key) if product == "android" else "",
    }, changes or "No product code changes since the previous release."


if __name__ == "__main__":
    outputs, notes = plan(
        os.environ["PRODUCT"],
        os.environ["VERSION"],
        docker=os.environ["DOCKER"] == "true",
        linux=os.environ["LINUX_PACKAGES"] == "true",
        windows=os.environ["WINDOWS"] == "true",
    )
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        for field, value in outputs.items():
            print(f"{field}={value}", file=out)
    Path(os.environ["RUNNER_TEMP"], "changes.md").write_text(
        "## Changes\n\n" + notes + "\n"
    )
