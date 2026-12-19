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
manifest="indexes/$channel.json"
jq -e --arg v "$version" 'select(.server == $v) | .hashes = {}' packages/plan.json > "$manifest"
stamp=$(jq -er .stamp "$manifest")
runtime=$(jq -er .runtime.revision "$manifest")
ffmpeg=$(jq -er .ffmpeg.revision "$manifest")
for arch in x86_64 arm64; do
    deb=amd64 rpm_arch=x86_64
    if [[ $arch == arm64 ]]; then deb=arm64 rpm_arch=aarch64; fi
    dir="indexes/apt/$channel/$deb"
    repo="indexes/rpm/$channel/$rpm_arch"
    mkdir -p "$dir" "$repo"
    sums="ferelix-server-$version-linux-$arch.sha256"
    (cd packages && sha256sum --check "$sums")
    for name in "ferelix-server-$version-$arch" "ferelix-runtime-$runtime-$arch" "ferelix-ffmpeg-$ffmpeg-$arch"; do
        pkg=${name%%-[0-9]*}
        test "$(dpkg-deb -f "packages/$name.deb" Architecture)" = "$deb"
        test "$(dpkg-deb -f "packages/$name.deb" Package)" = "$pkg"
        test "$(rpm -qp --qf '%{NAME}.%{ARCH}' "packages/$name.rpm")" = "$pkg.$rpm_arch"
        if [[ $name == *-"$stamp"-* ]] || { [[ $pkg == ferelix-server ]] && ! jq -e .maintenance "$manifest" >/dev/null; }; then
            rpmsign --define '_gpg_name '"$key" --define '__gpg /usr/bin/gpg' --addsign "packages/$name.rpm"
        else
            for file in "$name".{deb,rpm}; do
                echo "$(jq -er --arg f "$file" '.hashes[$f]' packages/plan.json)  packages/$file" | sha256sum --check
            done
        fi
        rpmkeys --dbpath "$GNUPGHOME/rpm" --checksig "packages/$name.rpm" | grep 'signatures OK'
        ln -s "$PWD/packages/$name.deb" "$dir/"
        ln -s "$PWD/packages/$name.rpm" "$repo/"
    done
    (cd packages && sha256sum ferelix-*-"$arch".{deb,rpm} > "$sums")
    while read -r hash file; do
        jq --arg file "$file" --arg hash "$hash" '.hashes[$file]=$hash' "$manifest" > "$manifest.tmp"
        mv "$manifest.tmp" "$manifest"
    done <"packages/$sums"
    (
        cd "$dir"
        apt-ftparchive packages . > Packages
        test "$(grep -c '^Package: ferelix-' Packages)" = 3
        rm ./*.deb
        gzip -kn Packages
        apt-ftparchive -o APT::FTPArchive::Release::Origin=Ferelix release . > "$GNUPGHOME/Release"
        mv "$GNUPGHOME/Release" .
        gpg --batch -u "$key" --clearsign -o InRelease Release
    )
    createrepo_c "$repo"
    rm "$repo"/*.rpm
    grep -q 'type="primary"' "$repo/repodata/repomd.xml"
    gpg --batch -u "$key" --armor --detach-sign "$repo/repodata/repomd.xml"
done
cp "$manifest" packages/plan.json
sed -e "s/@CHANNEL@/$channel/" -e '/^@KEY@$/r linux/repository/ferelix.asc' -e '/^@KEY@$/d' \
    linux/repository/install.sh > "packages/ferelix-install-$channel.sh"
gpg --batch -u "$key" --armor --detach-sign "packages/ferelix-install-$channel.sh"
