"""Plan a release from local history without mutating tags or contacting GitHub."""

import os
import re
import subprocess
from pathlib import Path

PRODUCTS = {
    "server": ("Ferelix Server", ["server", "clients/web", "windows", "linux", "docker", ".dockerignore"]),
    "tizen": ("Ferelix Tizen", ["clients/tizen", "clients/shared", "docs/tizen", "clients/web/src/api", "clients/web/src/services/playerUi.ts"]),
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


def legacy_android_code(key):
    # Reserve 100 increments per patch, in alpha / beta / rc / stable order.
    major, minor, patch, phase, number = key
    code = (
        ((major * 1000 + minor) * 1000 + patch) * 100 + phase * 30 + (number or 1) + 2
    )
    if minor >= 1000 or patch >= 1000 or number > 30 or code > 2_100_000_000:
        raise ValueError("Android version out of range")
    return code


def build_code(commit="HEAD", *, internal=False):
    """Reserve the first code of each main commit for its automatic build."""
    if git("rev-parse", "--is-shallow-repository") != "false":
        raise ValueError("Android numbering requires full history")
    height = int(git("rev-list", "--first-parent", "--count", commit))
    slot = 0
    if not internal:
        slot = 1 + len(git("tag", "--points-at", commit, "--list", "android/v*").splitlines())
    # Start above all historical APKs (alpha.16 was 100018).
    code = 200_000 + height * 100 + slot
    if slot >= 100 or code > 2_100_000_000:
        raise ValueError("Android version code exhausted")
    return code


def resolve_version(product, request):
    """Allocate from published tags while the workflow holds the release lock."""
    automatic = request.endswith(("-alpha", "-beta", "-rc"))
    candidate = request + ".1" if automatic else request
    key = version_key(candidate)
    series = candidate.rsplit(".", 1)[0] if key[3] != 3 else None
    if product == "tizen":
        tags = git("tag", "--list", "tizen/v*").splitlines()
        last = max((version_key(tag.split("/v")[1]) for tag in tags), default=None)
        if automatic and last and key[:4] == last[:4]:
            candidate = f"{series}.{last[4] + 1}"
        if version_key(candidate)[4] > 30:
            raise ValueError("Tizen allows 30 builds per prerelease phase")
        return candidate
    tags = git("tag", "--list", "server/v*", "android/v*", "android-tv/v*").splitlines()

    def tag_key(tag):
        return version_key(tag.split("/v")[1])

    latest = max(tags, key=tag_key, default=None)
    # Never backfill the old independent sequences, even on the alpha.14 commit.
    floor = version_key("0.1.0-alpha.14")
    last_key = max(floor, tag_key(latest)) if latest else floor
    if key[:4] < last_key[:4]:
        raise ValueError(f"Release series precedes {latest}")
    if latest:
        subprocess.run(["git", "merge-base", "--is-ancestor", latest, "HEAD"], check=True)

    previous = latest.split("/v")[1] if latest else None
    same_series = key[:4] == last_key[:4]
    if (
        same_series
        and last_key > floor
        and f"{product}/v{previous}" not in tags
        and git("rev-parse", latest + "^{commit}") == git("rev-parse", "HEAD")
    ):
        version = previous
    elif series:
        number = last_key[4] + 1 if same_series else 1
        version = f"{series}.{number}"
    elif same_series:
        raise ValueError(f"Stable version already assigned to {latest}")
    else:
        version = candidate

    if not automatic and request != version:
        raise ValueError(f"Expected shared version {version}, got {request}")
    # Keep the existing limits on shared release series.
    legacy_android_code(version_key(version))
    return version


def plan(product, version, *, channel, docker=True, linux=True, windows=True):
    name, paths = PRODUCTS[product]
    key = version_key(version)
    if channel not in {"stable", "preview"}:
        raise ValueError("Expected stable or preview")
    if product == "server" and not docker:
        if channel == "stable":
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
        "prerelease": "true" if channel == "preview" else "false",
        "code": build_code() if product == "android" else "",
    }, changes or "No product code changes since the previous release."


if __name__ == "__main__":
    product = os.environ["PRODUCT"]
    version = resolve_version(product, os.environ["VERSION"])
    outputs, notes = plan(
        product,
        version,
        channel=os.environ["CHANNEL"],
        docker=os.environ["DOCKER"] == "true",
        linux=os.environ["LINUX_PACKAGES"] == "true",
        windows=os.environ["WINDOWS"] == "true",
    )
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"version={version}", file=out)
        for field, value in outputs.items():
            print(f"{field}={value}", file=out)
    Path(os.environ["RUNNER_TEMP"], "changes.md").write_text(
        "## Changes\n\n" + notes + "\n"
    )
