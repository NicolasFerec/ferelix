#!/usr/bin/env bash
# Run only in a temporary directory, with an ephemeral public key and packages.
set -euo pipefail
root=$PWD
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
mkdir -p linux/repository
mv "$root/packages" .
export GNUPGHOME="$work/keys"
mkdir -m 700 keys
gpg --batch --passphrase '' --quick-generate-key 'Test Desktop <desktop@example.org>' rsa3072 sign 1d
gpg --armor --export > linux/repository/ferelix.asc
gpg --export-secret-keys | bash "$root/clients/desktop/indexes.sh"
for arch in amd64 arm64; do gpg --verify "indexes/apt/desktop/$arch/InRelease"; done
for arch in x86_64 aarch64; do gpg --verify "indexes/rpm/desktop/$arch/repodata/repomd.xml.asc"; done
cp -r indexes/apt/desktop/parts previous
rm -r indexes
rm packages/ferelix-desktop-installer-*.asc
gpg --export-secret-keys | bash "$root/clients/desktop/indexes.sh"
test "$(find packages -name 'ferelix-desktop-[0-9]*.deb' | wc -l)" = 2
test "$(find packages -name 'ferelix-desktop-[0-9]*.rpm' | wc -l)" = 2
