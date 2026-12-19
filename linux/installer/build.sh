#!/usr/bin/env bash
# Run from linux/ after verifying nFPM in build.sh.
set -euo pipefail
export CHANNEL=stable
if [[ $1 == *-* ]]; then CHANNEL=preview; fi
export VERSION=${1/-/\~}
mkdir -p cache/installer
sed -e "s/@CHANNEL@/$CHANNEL/" -e '/^@KEY@$/r repository/ferelix.asc' -e '/^@KEY@$/d' \
    repository/install.sh > cache/installer/install
for type in deb rpm; do
    cache/nfpm package --config installer/nfpm.yml --packager "$type" \
        --target "cache/installer/ferelix-installer-$CHANNEL.$type"
done
