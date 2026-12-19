#!/usr/bin/env bash
# Run in a clean release job. The signing subkey is supplied on stdin.
set -euo pipefail
version=${1:?version}
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-(alpha|beta|rc)\.[1-9][0-9]*)?$ ]] || exit 2
channel=stable
if [[ $version == *-* ]]; then channel=preview; fi
export GNUPGHOME
GNUPGHOME=$(mktemp -d)
trap 'gpgconf --kill gpg-agent; rm -rf "$GNUPGHOME"' EXIT
gpg --batch --import
key=$(gpg --show-keys --with-colons linux/repository/ferelix.asc | awk -F: '$1=="fpr" && !seen++ {print $10}')
gpg --batch --export --armor "$key" | cmp - linux/repository/ferelix.asc
rpm --dbpath "$GNUPGHOME/rpm" --import linux/repository/ferelix.asc
mkdir -p indexes/keys
cp linux/repository/ferelix.asc indexes/keys/
for arch in x86_64 arm64; do
    deb=amd64 rpm_arch=x86_64
    if [[ $arch == arm64 ]]; then deb=arm64 rpm_arch=aarch64; fi
    name="ferelix-server-$version-$arch"
    dir="indexes/apt/$channel/$deb"
    repo="indexes/rpm/$channel/$rpm_arch"
    mkdir -p "$dir" "$repo"
    (
        cd packages
        sha256sum --check "ferelix-server-$version-linux-$arch.sha256"
        test "$(dpkg-deb -f "$name.deb" Architecture)" = "$deb"
        test "$(rpm -qp --qf '%{ARCH}' "$name.rpm")" = "$rpm_arch"
        rpmsign --define '_gpg_name '"$key" --define '__gpg /usr/bin/gpg' --addsign "$name.rpm"
        rpmkeys --dbpath "$GNUPGHOME/rpm" --checksig "$name.rpm" | grep 'signatures OK'
        sha256sum "$name.deb" "$name.rpm" > "ferelix-server-$version-linux-$arch.sha256"
    )
    (
        cd "$dir"
        ln -s "$OLDPWD/packages/$name.deb" .
        apt-ftparchive packages . > Packages
        grep -q '^Package: ferelix-server$' Packages
        rm "$name.deb"
        gzip -kn Packages
        apt-ftparchive -o APT::FTPArchive::Release::Origin=Ferelix release . > "$GNUPGHOME/Release"
        mv "$GNUPGHOME/Release" .
        gpg --batch -u "$key" --clearsign -o InRelease Release
    )
    # Only metadata goes into the index branch. Caddy routes the RPM to Releases.
    ln -s "$PWD/packages/$name.rpm" "$repo/"
    createrepo_c "$repo"
    rm "$repo/$name.rpm"
    grep -q 'type="primary"' "$repo/repodata/repomd.xml"
    gpg --batch -u "$key" --armor --detach-sign "$repo/repodata/repomd.xml"
done
