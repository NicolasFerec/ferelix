#!/usr/bin/env bash
set -euo pipefail
# Serialize with concurrent server index pushes using normal fast-forward pushes.
for attempt in 1 2 3; do
 git fetch origin linux-repository
 tree=$(mktemp -d)
 git worktree add --detach "$tree" FETCH_HEAD
 for channel in preview stable; do
   if [[ $channel == stable && $VERSION == *-* ]]; then continue; fi
   for type in rpm apt; do
     mkdir -p "$tree/$type/desktop/$channel"
     cp -r "indexes/$type/desktop/." "$tree/$type/desktop/$channel/"
   done
 done
 git -C "$tree" add apt/desktop rpm/desktop
 git -C "$tree" -c user.name=github-actions -c user.email=github-actions@github.com commit -m "Desktop $VERSION"
 if git -C "$tree" push origin HEAD:refs/heads/linux-repository; then exit 0; fi
 git worktree remove "$tree"
 sleep "$attempt"
done
exit 1
