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
 parts="indexes/apt/desktop/parts/$arch"
 mkdir -p "$dir" "$repo" "$parts"
 for name in ferelix-desktop{,-host}; do
   pkg="packages/$name-$VERSION-$arch"
   test "$(dpkg-deb -f "$pkg.deb" Architecture)" = "$deb"
   test "$(dpkg-deb -f "$pkg.deb" Package)" = "$name"
   test "$(rpm -qp --qf '%{NAME}.%{ARCH}' "$pkg.rpm")" = "$name.$arch"
   part="$parts/$name"
   revision=$(dpkg-deb -f "$pkg.deb" Version)
   if [[ $name != ferelix-desktop && -f previous/$arch/$name/revision && $(cat "previous/$arch/$name/revision") == "$revision" ]]; then
     cp -r "previous/$arch/$name" "$part"
     rm "$pkg.deb" "$pkg.rpm"
     continue
   fi
   mkdir "$part"
   echo "$revision" > "$part/revision"
   rpmsign --define "_gpg_name $key" --define '__gpg /usr/bin/gpg' --addsign "$pkg.rpm"
   rpmkeys --dbpath "$GNUPGHOME/rpm" --checksig "$pkg.rpm" | grep 'signatures OK'
   ln -s "$PWD/$pkg.deb" "$PWD/$pkg.rpm" "$part/"
   (cd "$part" && apt-ftparchive packages . > Packages && createrepo_c --no-database .)
   rm "$part"/*.deb "$part"/*.rpm
 done
 cat "$parts"/*/Packages > "$dir/Packages"
 (
  cd "$dir"
  test "$(grep -c '^Package: ferelix-desktop' Packages)" = 2
  gzip -kn Packages
  apt-ftparchive -o APT::FTPArchive::Release::Origin=Ferelix release . > "$GNUPGHOME/Release"
  mv "$GNUPGHOME/Release" .
  gpg --batch -u "$key" --clearsign -o InRelease Release
 )
 mergerepo_c --omit-baseurl --no-database -o "$repo" -r "$PWD/$parts/ferelix-desktop" -r "$PWD/$parts/ferelix-desktop-host"
 gpg --batch -u "$key" --armor --detach-sign "$repo/repodata/repomd.xml"
done
# The bootstrap is downloaded once from the release, never from the update index.
channel=stable
if [[ $VERSION == *-* ]]; then channel=preview; fi
installer="packages/ferelix-desktop-installer-$channel"
test "$(dpkg-deb -f "$installer.deb" Package)" = ferelix-desktop-installer
test "$(dpkg-deb -f "$installer.deb" Architecture)" = all
test "$(rpm -qp --qf '%{NAME}.%{ARCH}' "$installer.rpm")" = ferelix-desktop-installer.noarch
rpmsign --define "_gpg_name $key" --define '__gpg /usr/bin/gpg' --addsign "$installer.rpm"
rpmkeys --dbpath "$GNUPGHOME/rpm" --checksig "$installer.rpm" | grep 'signatures OK'
for file in "$installer".{deb,rpm}; do
    gpg --batch -u "$key" --armor --detach-sign "$file"
    gpg --batch --verify "$file.asc" "$file"
done
(cd packages && sha256sum ./*.deb ./*.rpm > desktop-linux.sha256)
