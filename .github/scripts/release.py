"""Plan a release from local history without mutating tags or contacting GitHub."""

import os
import re
import subprocess
from pathlib import Path

WEB = ["clients/web", "clients/shared"]
EXCLUDE = [":(exclude,glob)**/*.md", ":(exclude,glob)**/tests/**"]
DESKTOP_INSTALLER = ["linux/installer/show-progress", "linux/installer/postremove.sh", "linux/repository/ferelix.asc"]
PRODUCTS = {
    "desktop": ("Ferelix Desktop", [
        "clients/desktop", *DESKTOP_INSTALLER, *WEB, *EXCLUDE,
        ":(exclude)clients/desktop/capture.mjs", ":(exclude)clients/desktop/windows-probe",
    ]),
    "server": ("Ferelix Server", ["server", *WEB, "windows", "linux", "docker", ".dockerignore", *EXCLUDE]),
    "tizen": ("Ferelix Tizen", ["clients/tizen", *WEB, *EXCLUDE]),
    "android": ("Ferelix Android", ["clients/android", *EXCLUDE, ":(exclude)clients/android/app/src/test", ":(exclude)clients/android/app/src/androidTest"]),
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


def latest_tag(product):
    patterns = [f"{product}/v*"]
    if product == "android":
        patterns.append("android-tv/v*")
    return max(
        git("tag", "--list", *patterns).splitlines(),
        key=lambda tag: version_key(tag.split("/v")[1]),
        default=None,
    )


def resolve_version(product, request):
    """Advance only this product, even when several share the same commit."""
    automatic = request.endswith(("-alpha", "-beta", "-rc"))
    candidate = request + ".1" if automatic else request
    key = version_key(candidate)
    latest = latest_tag(product)
    last = version_key(latest.split("/v")[1]) if latest else None
    if last and key[:4] < last[:4]:
        raise ValueError(f"Release series precedes {latest}")
    if key[3] != 3:
        number = last[4] + 1 if last and last[:4] == key[:4] else 1
        candidate = f"{candidate.rsplit('.', 1)[0]}.{number}"
        if number > 30:
            raise ValueError("Select the next preview phase")
    elif last and key == last:
        raise ValueError(f"Stable version already assigned to {latest}")
    if not automatic and request != candidate:
        raise ValueError(f"Expected {product} version {candidate}, got {request}")
    if product == "android":
        android_code(version_key(candidate))
    return candidate


def plan(product, version, *, channel, since=None, docker=True, linux=True, windows=True):
    name, paths = PRODUCTS[product]
    key = version_key(version)
    if channel not in {"stable", "preview"}:
        raise ValueError("Expected stable or preview")
    if ("-" in version) != (channel == "preview"):
        raise ValueError(f"{version} does not match the {channel} channel")
    if product == "server" and not docker:
        if channel == "stable":
            raise ValueError("Stable server releases require Docker for latest")
        if not (linux or windows):
            raise ValueError("Select at least one server distribution")
    prefix = f"{product}/v"
    if product == "android":
        paths = ["clients/android-tv", *paths]
    previous = latest_tag(product)
    if previous:
        if key <= version_key(previous.split("/v")[1]):
            raise ValueError(f"Version must be newer than {previous}")
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", previous, "HEAD"], check=True
        )
    if since is not None:
        previous = since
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
        "code": android_code(key) if product == "android" else "",
    }, changes or "No product code changes since the previous release."


if __name__ == "__main__":
    product = os.environ["PRODUCT"]
    version = resolve_version(product, os.environ["VERSION"])
    outputs, notes = plan(
        product,
        version,
        channel=os.environ["CHANNEL"],
        since=os.environ.get("PREVIOUS"),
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
