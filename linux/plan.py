"""Resolve a Linux channel once for both architectures, without signing credentials."""

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ARCHES = {"x86_64": "64", "arm64": "arm64"}
COMPONENTS = ("runtime", "ffmpeg")
CACHE = Path("linux/cache")


def gh(path):
    return json.loads(subprocess.check_output(["gh", "api", path]))


def published(channel):
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = "linux-repository"
    refs = gh(f"repos/{repo}/git/matching-refs/heads/{branch}")
    for ref in refs:
        if ref["ref"] != f"refs/heads/{branch}":
            continue
        tree = gh(f"repos/{repo}/git/trees/{ref['object']['sha']}")
        for item in tree["tree"]:
            if item["path"] == f"{channel}.json":
                return json.loads(base64.b64decode(gh(item["url"])["content"]))
    return {}


def version(text):
    return tuple(map(int, re.split("[.+-]", text)))


def upstream(name, policy, python):
    repo = policy["repository"]
    candidates = {}
    releases = (
        [gh(f"repos/{repo}/releases/latest")]
        if name == "runtime"
        else gh(f"repos/{repo}/releases?per_page=50")
    )
    for release in releases:
        if release["draft"] or release["prerelease"]:
            continue
        assets = {asset["name"]: asset for asset in release["assets"]}
        if name == "ffmpeg":
            v = release["tag_name"].removeprefix("v")
            if not re.fullmatch(re.escape(policy["series"]) + r"\.\d+-\d+", v) or version(v) < version(
                policy["minimum"]
            ):
                continue
            files = {a: f"jellyfin-ffmpeg_{v}_portable_linux{s}-gpl.tar.xz" for a, s in ARCHES.items()}
        else:
            series = python.rsplit(".", 1)[0]
            match = next(
                (
                    re.fullmatch(
                        r"cpython-("
                        + re.escape(series)
                        + r"\.\d+\+\d+)-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz",
                        f,
                    )
                    for f in assets
                    if f.startswith(f"cpython-{series}.")
                    and f.endswith("-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz")
                    and "t+" not in f
                ),
                None,
            )
            if not match or version(match[1])[:3] < version(python):
                continue
            v = match[1]
            files = {
                a: f"cpython-{v}-{cpu}-unknown-linux-gnu-install_only_stripped.tar.gz"
                for a, cpu in (("x86_64", "x86_64"), ("arm64", "aarch64"))
            }
        if not all(f in assets for f in files.values()):
            continue
        inputs = {}
        for arch, file in files.items():
            asset = assets[file]
            if not re.fullmatch("sha256:[0-9a-f]{64}", asset.get("digest") or ""):
                raise ValueError(f"Missing digest for {file}")
            url = asset["browser_download_url"]
            if not url.startswith(f"https://github.com/{repo}/releases/download/"):
                raise ValueError(url)
            inputs[arch] = {"url": url, "sha256": asset["digest"][7:]}
        candidates[version(v)] = {"version": v, "assets": inputs}
    if not candidates:
        raise ValueError(f"No compatible release in {repo}")
    return candidates[max(candidates)]


def requirements():
    # Keep the released project's constraints. Allow patch updates of locked
    # packages only. Never run sdist builds in the resolver.
    pins = subprocess.check_output(
        [
            "uv",
            "export",
            "--directory",
            "server",
            "--locked",
            "--no-default-groups",
            "--no-emit-project",
            "--no-hashes",
            "--no-annotate",
            "--no-header",
        ],
        text=True,
    )
    constraints = CACHE / "constraints.txt"
    constraints.write_text(re.sub(r"==([0-9]+\.[0-9]+\.[0-9]+)(?= |$)", r"~=\1", pins, flags=re.MULTILINE))
    data = subprocess.check_output(
        [
            "uv",
            "pip",
            "compile",
            "server/pyproject.toml",
            "-c",
            str(constraints),
            "--universal",
            "--generate-hashes",
            "--no-build",
            "--no-header",
            "--no-annotate",
            "--exclude-newer",
            max(
                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 259200)),
                *re.findall(r'upload-time = "([^"]+)"', Path("server/uv.lock").read_text()),
            ),
        ]
    )
    (CACHE / "runtime.txt").write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def revision(old, new, stamp):
    if old:
        if version(new["version"]) < version(old["version"]):
            raise ValueError("Upstream rollback")
        if new["version"] == old["version"] and new["assets"] != old["assets"]:
            raise ValueError("Upstream replaced an existing release")
        if all(old.get(k) == v for k, v in new.items()):
            return old
        if stamp <= old["revision"]:
            raise ValueError("Non-increasing package revision")
    return dict(new, revision=stamp)


def promotion_plan(server, old):
    """Pin the exact published packages, even if preview has since moved on."""
    subprocess.run(
        ["git", "fetch", "--no-tags", "--filter=blob:none", "origin", "refs/heads/linux-repository"],
        check=True,
    )
    commits = subprocess.check_output(
        ["git", "log", "--format=%H", "FETCH_HEAD", "--", "preview.json"], text=True
    )
    for commit in commits.splitlines():
        source = json.loads(subprocess.check_output(["git", "show", f"{commit}:preview.json"]))
        if source["server"] == server:
            break
    else:
        raise ValueError(f"No published Linux preview for {server}")
    for name in COMPONENTS:
        if old and source[name]["revision"] < old[name]["revision"]:
            raise ValueError(f"Promotion would downgrade {name}")
    return {
        **source,
        "channel": "stable",
        "promotion": commit,
        "server_channel": "preview",
        "maintenance": False,
        "previous": old.get("stamp", 0),
        "stamp": int(time.time()),
    }


def write_plan(plan):
    (CACHE / "plan.json").write_text(json.dumps(plan, indent=2))
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"version={plan['server']}", file=out)
        print(f"runtime={str(plan['runtime']['revision'] == plan['stamp']).lower()}", file=out)
        if "baseline" in plan:
            baseline = plan["baseline"]
            print(f"baseline={baseline['runtime']}-{baseline['ffmpeg']}", file=out)


def main():
    CACHE.mkdir(exist_ok=True)
    server, channel = sys.argv[1:]
    maintenance = not server
    if channel not in {"preview", "stable"}:
        raise ValueError(channel)
    if not maintenance and not re.fullmatch(r"\d+\.\d+\.\d+(-(alpha|beta|rc)\.[1-9]\d*)?", server):
        raise ValueError(server)
    old = published(channel)
    if os.environ.get("PROMOTE") == "true":
        if maintenance or channel != "stable":
            raise ValueError("Promotion requires an explicit stable target and server version")
        write_plan(promotion_plan(server, old))
        return
    if maintenance and not old:
        print(f"No published {channel} channel yet")
        return
    if maintenance:
        server = old["server"]
        if not re.fullmatch(r"\d+\.\d+\.\d+(-(alpha|beta|rc)\.\d+)?", server):
            raise ValueError(server)
        # Resolve against released requirements, never unreleased main.
        tag = f"refs/tags/server/v{server}"
        subprocess.run(["git", "fetch", "--no-tags", "origin", tag], check=True)
        subprocess.run(
            [
                "git",
                "restore",
                "--source=FETCH_HEAD",
                "server/pyproject.toml",
                "server/uv.lock",
                ".python-version",
            ],
            check=True,
        )
    python = Path(".python-version").read_text().strip()
    policy = json.loads(Path("linux/components.json").read_text())
    stamp = int(time.time())
    plan = {"server": server, "stamp": stamp, "maintenance": maintenance, "previous": old.get("stamp", 0)}
    plan["channel"] = channel
    plan["server_channel"] = old.get("server_channel", channel) if maintenance else channel
    # Both repositories will serve the same signed packages for a stable release.
    preview = published("preview") if channel == "stable" and not maintenance else {}
    if channel == "stable" and not maintenance:
        plan["preview_previous"] = preview.get("stamp", 0)
    for name in COMPONENTS:
        item = upstream(name, policy[name], python)
        # A packaging fix can require a new revision even at the same upstream version.
        recipe = hashlib.sha256()
        for file in (f"{name}.yml", "preinstall.sh", "resume.sh", "postremove.sh"):
            recipe.update((Path("linux") / file).read_bytes())
        item["recipe"] = recipe.hexdigest()
        if name == "runtime":
            item["requirements"] = requirements()
        plan[name] = revision(old.get(name), item, stamp)
        if preview:
            # A preview maintenance build may be newer than the stable baseline.
            # Rebuild in that case, since reuse requires the stable channel's hashes.
            candidate = revision(preview[name], item, stamp)
            if candidate["revision"] > plan[name]["revision"]:
                plan[name] = dict(item, revision=stamp)
    if maintenance and all(plan[n]["revision"] != stamp for n in COMPONENTS):
        print("No changes")
        return
    if old:
        plan["baseline"] = {name: old[name]["revision"] for name in COMPONENTS}
    plan["hashes"] = old.get("hashes", {})
    write_plan(plan)


if __name__ == "__main__":
    main()
