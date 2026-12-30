#!/usr/bin/env bash
# Allow cached GitHub metadata to expire before failing publication.
set -euo pipefail
version=${1:?version}
channel=${2:?channel}
[[ $channel == stable || $channel == preview ]] || exit 2
base=https://repo.ferelix.app
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
fetch() {
    curl --proto '=https' --proto-redir '=https' --max-time 30 -fsSL "$base/$1" -o "$temp/body"
}
current() {
    for index in keys/ferelix.asc apt/"$channel"/{amd64,arm64}/{InRelease,Packages.gz} rpm/"$channel"/{x86_64,aarch64}/repodata/repomd.xml{,.asc}; do
        fetch "$index" && cmp -s "$temp/body" "indexes/$index" || return 1
    done
}
for attempt in {1..20}; do
    if current; then
        for arch in arm64 x86_64; do
            for type in deb rpm; do
                path=apt/$channel/${arch/x86_64/amd64}
                if [[ $type == rpm ]]; then path=rpm/$channel/${arch/arm64/aarch64}; fi
                for file in $(jq -r '.hashes | keys[]' "indexes/$channel.json"); do
                    [[ $file == *-"$arch.$type" ]] || continue
                    curl --proto '=https' --proto-redir '=https' -fsSL --max-time 30 --retry 2 --range 0-127 \
                        "$base/$path/$file" -o "$temp/body"
                    test "$(wc -c < "$temp/body")" -eq 128
                done
            done
        done
        exit 0
    fi
    echo "Waiting for $index to refresh (attempt $attempt)"
    sleep 30
done
exit 1
