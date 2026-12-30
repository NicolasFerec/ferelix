#!/usr/bin/env bash
# A public download must refer to the same source as the signed Linux packages.
set -euo pipefail
version=${1:?version}
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-(alpha|beta|rc)\.[1-9][0-9]*)?$ ]] || exit 2
repo=repos/${GITHUB_REPOSITORY:?}
gh api "$repo/releases/latest" | jq -e --arg tag "v$version" '
    .tag_name == $tag and .draft == false and .prerelease == false and .immutable != true
' >/dev/null
server=$(gh api "$repo/commits/server/v$version" --jq .sha)
public=$(gh api "$repo/commits/v$version" --jq .sha)
[[ $server =~ ^[0-9a-f]{40}$ && $server == "$public" ]]
