"""Plan one manual publication against the public history of each channel."""

import json
import os
import sys

from release import PRODUCTS, VERSION, git, plan, resolve_version, version_key


def baseline(product, channel, releases):
    candidates = []
    for tag, preview in releases:
        prefix = product + "/v"
        if product in ("server", "android") and tag == "v0.1.0-alpha.15":
            prefix = "v"  # Historical joint public download.
        elif product == "android" and tag.startswith("android-tv/v"):
            prefix = "android-tv/v"
        if not tag.startswith(prefix) or preview != (channel == "preview"):
            continue
        version = tag.removeprefix(prefix)
        if VERSION.fullmatch(version):
            candidates.append((version_key(version), tag))
    return max(candidates)[1] if candidates else ""


def next_request(product, channel):
    patterns = ["tizen/v*"] if product == "tizen" else ["server/v*", "android/v*", "android-tv/v*"]
    tags = git("tag", "--list", *patterns).splitlines()
    if not tags:
        return "0.1.0-alpha" if channel == "preview" else "0.1.0"
    latest = max(tags, key=lambda tag: version_key(tag.split("/v")[1]))
    version = latest.split("/v")[1]
    # Completing a partial publication can reuse the other product's number.
    if (
        f"{product}/v{version}" not in tags
        and ("-" in version) == (channel == "preview")
        and git("rev-parse", latest + "^{commit}") == git("rev-parse", "HEAD")
    ):
        return version
    major, minor, patch, phase, number = version_key(version)
    if phase == 3 or (channel == "preview" and phase == 2 and number == 30):
        patch += 1
        phase = 0
    elif number == 30:
        phase += 1
    base = f"{major}.{minor}.{patch}"
    if channel == "stable":
        return base
    return base + "-" + ("alpha", "beta", "rc")[phase]


def select(target, channel, releases, override="", **options):
    selected = []
    for product in PRODUCTS if target == "changed" else [target]:
        previous = baseline(product, channel, releases)
        if target == "changed" and previous:
            paths = PRODUCTS[product][1]
            if not git("diff", "--name-only", previous, "HEAD", "--", *paths):
                continue
        request = override or next_request(product, channel)
        version = resolve_version(product, request)
        plan(product, version, channel=channel, **options)
        selected.append(dict(product=product, version=version, previous=previous))
    return selected


if __name__ == "__main__":
    releases = []
    for line in sys.stdin:
        tag, flag = line.strip().split("\t")
        releases.append((tag, flag == "true"))
    products = select(
        os.environ["PRODUCT"], os.environ["CHANNEL"], releases, os.environ["VERSION"],
        docker=os.environ["DOCKER"] == "true",
        linux=os.environ["LINUX_PACKAGES"] == "true",
        windows=os.environ["WINDOWS"] == "true",
    )
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("products=" + json.dumps(products), file=out)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
        if not products:
            print("No product changes to publish.", file=out)
        for item in products:
            print(f"- {item['product']} v{item['version']} (since {item['previous'] or 'first build'})", file=out)
