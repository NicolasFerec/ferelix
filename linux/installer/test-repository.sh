#!/usr/bin/env bash
# Build an offline channel from the lifecycle test packages, never production keys.
set -euo pipefail
type=$1
root=$2
export GNUPGHOME
GNUPGHOME=$(mktemp -d)
trap 'gpgconf --kill gpg-agent; rm -rf "$GNUPGHOME"' EXIT
gpg --batch --passphrase '' --quick-generate-key 'Ferelix installer test' rsa2048 sign 0
key=$(gpg --with-colons --list-keys | awk -F: '$1=="fpr" && !seen++ {print $10}')
gpg --armor --export "$key" >"$root/test.asc"
channel=$(sed -n 's/^channel=//p' cache/installer/install)
arch=$(uname -m)
if [[ $type == deb ]]; then
    arch=${arch/x86_64/amd64}
    arch=${arch/aarch64/arm64}
    repo="$root/apt/$channel/$arch"
else
    repo="$root/rpm/$channel/$arch"
fi
mkdir -p "$repo"
cp cache/baseline/*."$type" "$repo/"
(
    cd "$repo"
    if [[ $type == deb ]]; then
        apt-ftparchive packages . >Packages
        apt-ftparchive release . >Release
        gpg --batch --clearsign -o InRelease Release
    else
        rpm --delsign ./*.rpm
        rpmsign --define "_gpg_name $key" --define '__gpg /usr/bin/gpg' --addsign ./*.rpm
        createrepo_c .
        gpg --batch --armor --detach-sign repodata/repomd.xml
    fi
)
sed -e 's|^base=.*|base=file:///srv/installer-test|' \
    -e "/^-----BEGIN PGP PUBLIC KEY BLOCK-----/r $root/test.asc" \
    -e '/^-----BEGIN PGP PUBLIC KEY BLOCK-----/,/^-----END PGP PUBLIC KEY BLOCK-----/d' \
    cache/installer/install >"$root/install"
chmod 755 "$root" "$root/install"
