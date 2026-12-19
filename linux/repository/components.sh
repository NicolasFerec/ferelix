#!/usr/bin/env bash
# Publish only new component revisions. Never edit a previous server release.
set -euo pipefail
cd packages
stamp=$(jq -er .stamp plan.json)
assets=()
notes=$(mktemp)
trap 'rm -f "$notes"' EXIT
for name in runtime ffmpeg; do
    if [[ $(jq -er ".$name.revision" plan.json) == "$stamp" ]]; then
        assets+=("ferelix-$name-$stamp-"{arm64,x86_64}.{deb,rpm})
        printf 'ferelix-%s %s (upstream %s)\n\n' "$name" "$stamp" "$(jq -er ".$name.version" plan.json)" >> "$notes"
    fi
done
if (( ${#assets[@]} == 0 )); then exit 0; fi
if [[ $(jq -er .runtime.revision plan.json) == "$stamp" ]]; then assets+=(runtime.txt); fi
tag="linux/v$stamp"
assets+=(plan.json)
if gh release view "$tag" >/dev/null 2>&1; then
    # Retrying after a failed index push is safe only for identical assets.
    tmp=$(mktemp -d)
    gh release download "$tag" -D "$tmp"
    for file in "${assets[@]}"; do cmp "$file" "$tmp/$file"; done
else
    gh release create "$tag" --target "$GITHUB_SHA" --prerelease --latest=false \
        --title "Linux components $stamp" --notes-file "$notes" "${assets[@]}"
fi
