#!/usr/bin/env bash
# Keep the client repository separate so upgrading the client cannot install
# server packages or switch a local server's channel.
set -euo pipefail
export GNUPGHOME
GNUPGHOME=$(mktemp -d)
trap 'gpgconf --kill gpg-agent; rm -rf "$GNUPGHOME"' EXIT
gpg --batch --import
key=$(gpg --show-keys --with-colons linux/repository/ferelix.asc | awk -F: '$1=="fpr" && !seen++ {print $10}')
gpg --batch --export --armor "$key" | cmp - linux/repository/ferelix.asc
rpm --dbpath "$GNUPGHOME/rpm" --import linux/repository/ferelix.asc
for arch in x86_64 aarch64; do
 deb=amd64
 if [[ $arch == aarch64 ]]; then deb=arm64; fi
 dir="indexes/apt/desktop/$deb"
 repo="indexes/rpm/desktop/$arch"
 mkdir -p "$dir" "$repo"
 for name in ferelix-desktop{,-host,-engine}; do
   pkg="packages/$name-$VERSION-$arch"
   test "$(dpkg-deb -f "$pkg.deb" Architecture)" = "$deb"
   test "$(dpkg-deb -f "$pkg.deb" Package)" = "$name"
   test "$(rpm -qp --qf '%{NAME}.%{ARCH}' "$pkg.rpm")" = "$name.$arch"
   rpmsign --define "_gpg_name $key" --define '__gpg /usr/bin/gpg' --addsign "$pkg.rpm"
   rpmkeys --dbpath "$GNUPGHOME/rpm" --checksig "$pkg.rpm" | grep 'signatures OK'
   ln -s "$PWD/$pkg.deb" "$dir/"
   ln -s "$PWD/$pkg.rpm" "$repo/"
 done
 (
  cd "$dir"
  apt-ftparchive packages . > Packages
  test "$(grep -c '^Package: ferelix-desktop' Packages)" = 3
  rm ./*.deb
  gzip -kn Packages
  apt-ftparchive -o APT::FTPArchive::Release::Origin=Ferelix release . > "$GNUPGHOME/Release"
  mv "$GNUPGHOME/Release" .
  gpg --batch -u "$key" --clearsign -o InRelease Release
 )
 createrepo_c --no-database "$repo"
 rm "$repo"/*.rpm
 gpg --batch -u "$key" --armor --detach-sign "$repo/repodata/repomd.xml"
done
(cd packages && sha256sum ./*.deb ./*.rpm > desktop-linux.sha256)
