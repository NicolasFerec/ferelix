"""Select fast PR suites. Interface checks run separately."""

import subprocess


def checks(paths):
    web = server = False
    for path in paths:
        if path.startswith(("clients/android/", "docs/")) or path == "README.md":
            continue
        if path.startswith("clients/web/"):
            web = True
        elif path.startswith("server/tests/"):
            server = True
        else:
            # API, tooling and unknown changes can affect both clients.
            return True, True
    return web, server


def product_checks(paths):
    """Run both clients on shared changes, including server projections."""
    return any(
        path.startswith(("clients/", "server/app/", "design/", "contracts/", "specs/", ".agents/skills/ferelix-"))
        or path
        in {
            ".github/actions/build-desktop/action.yml",
            ".github/workflows/ci.yml",
            ".github/workflows/android.yml",
            ".github/workflows/visuals.yml",
            ".github/scripts/check_scope.py",
            "dev/tokens.mjs",
            "dev/parity.mjs",
            "dev/capture-android.sh",
            "AGENTS.md",
        }
        for path in paths
    )


if __name__ == "__main__":
    diff = subprocess.check_output(["git", "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD"])
    paths = diff.decode(errors="surrogateescape").split("\0")
    web, server = checks(filter(None, paths))
    product = product_checks(paths)
    web = web or product
    print(f"product={str(product).lower()}")
    print(f"web={str(web).lower()}")
    print(f"server={str(server).lower()}")
