"""Select PR checks conservatively. Releases always run both suites."""

import subprocess


def checks(paths):
    web = server = False
    for path in paths:
        if path.startswith(("clients/android-tv/", "docs/")) or path == "README.md":
            continue
        if path.startswith("clients/web/"):
            web = True
        elif path.startswith("server/tests/"):
            server = True
        else:
            # API, tooling and unknown changes can affect both clients.
            return True, True
    return web, server


if __name__ == "__main__":
    diff = subprocess.check_output(
        ["git", "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD"]
    )
    paths = diff.decode(errors="surrogateescape").split("\0")
    web, server = checks(filter(None, paths))
    print(f"web={str(web).lower()}")
    print(f"server={str(server).lower()}")
