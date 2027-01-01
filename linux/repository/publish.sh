#!/usr/bin/env bash
# Publish only generated metadata. Stable server releases update both indexes in one commit.
set -euo pipefail
version=${1:?version}
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-(alpha|beta|rc)\.[1-9][0-9]*)?$ ]] || exit 2
channel=${2:?channel}
[[ $channel == stable || $channel == preview ]] || exit 2
branch=refs/heads/linux-repository
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
export GIT_INDEX_FILE="$temp/index"
parent=()
remote=$(git ls-remote --heads origin "$branch")
if [[ -n $remote ]]; then
    git fetch --no-tags origin "$branch"
    previous=$(git rev-parse FETCH_HEAD)
    parent=(-p "$previous")
    git read-tree "$previous"
fi
stage_channel() {
    local channel=$1 manifest="indexes/$1.json" last
    jq -e --arg v "$version" --arg c "$channel" '.channel == $c and .server == $v and .stamp > .previous' "$manifest" >/dev/null
    if [[ -n $remote ]] && git cat-file -e "$previous:$channel.json" 2>/dev/null; then
        git show "$previous:$channel.json" >"$temp/last"
        if ! cmp -s "$temp/last" "$manifest"; then
            test "$(jq -er .stamp "$temp/last")" = "$(jq -er .previous "$manifest")"
        fi
    fi
    if [[ -n $remote ]] && git cat-file -e "$previous:$channel.version" 2>/dev/null; then
        last=$(git show "$previous:$channel.version")
        dpkg --compare-versions "${version/-/\~}" ge "${last/-/\~}" || exit 1
    fi
    for arch in amd64 arm64; do test -s "indexes/apt/$channel/$arch/InRelease"; done
    for arch in x86_64 aarch64; do test -s "indexes/rpm/$channel/$arch/repodata/repomd.xml.asc"; done
    if find indexes \( -type l -o -name '*.deb' -o -name '*.rpm' \) | grep .; then exit 1; fi
    echo "$version" >"indexes/$channel.version"
    # Keep prior content-addressed repodata for clients with cached repomd.xml.
    git --work-tree="$PWD/indexes" add --ignore-removal -f -- "apt/$channel" "rpm/$channel" keys "$channel.version" "$channel.json"
    git --work-tree="$PWD/indexes" add -f -A -- "parts/$channel"
}

stage_channel "$channel"
if [[ $channel == stable ]] && jq -e 'has("preview_previous")' indexes/stable.json >/dev/null; then
    # All signed metadata uses relative filenames, so no re-signing or second build.
    for tree in apt rpm parts; do
        cp -aT "indexes/$tree/stable" "indexes/$tree/preview"
    done
    jq '.channel = "preview" | .previous = .preview_previous | del(.preview_previous)' \
        indexes/stable.json > indexes/preview.json
    stage_channel preview
fi
commit=$(git -c user.name=github-actions[bot] -c user.email=41898282+github-actions[bot]@users.noreply.github.com \
    commit-tree "$(git write-tree)" "${parent[@]}" -m "Publish Linux $channel $version")
git push origin "$commit:$branch"
