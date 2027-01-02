#!/usr/bin/env bash
set -euo pipefail

args=("$@")
if [[ "$PRODUCT" == android || "$PRODUCT" == tizen || "$PRODUCT" == desktop ]]; then
  args+=(--latest=false)
fi
if [[ "$PRERELEASE" == true ]]; then
  args+=(--prerelease)
elif [[ "$PRODUCT" == server ]]; then
  args+=(--draft)
fi
gh release create "$TAG" --target "$GITHUB_SHA" --title "$TITLE" --notes-file notes.md "${args[@]}"
if [[ "$PRODUCT" == server && "$PRERELEASE" == false ]]; then
  docker buildx imagetools create -t "$IMAGE:latest" -t "$IMAGE:preview" "$IMAGE@$DIGEST"
  gh release edit "$TAG" --draft=false --latest
elif [[ "$PRODUCT" == server && "$PRERELEASE" == true && -n "$DIGEST" ]]; then
  docker buildx imagetools create -t "$IMAGE:preview" "$IMAGE@$DIGEST"
fi
