#!/usr/bin/env bash
# Run from linux/ after verifying nFPM in build.sh.
set -euo pipefail
CHANNEL=$(jq -er '.channel | select(. == "preview" or . == "stable")' cache/plan.json)
export CHANNEL
export VERSION=${1/-/\~}
mkdir -p cache/installer
sed -e "s/@CHANNEL@/$CHANNEL/" -e '/^@KEY@$/r repository/ferelix.asc' -e '/^@KEY@$/d' \
    repository/install.sh > cache/installer/install
for type in deb rpm; do
    cache/nfpm package --config installer/nfpm.yml --packager "$type" \
        --target "cache/installer/ferelix-installer-$CHANNEL.$type"
done
