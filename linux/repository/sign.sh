#!/usr/bin/env bash
# Run in a clean release job. The signing subkey is supplied on stdin.
set -euo pipefail
version=${1:?version}
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+(-(alpha|beta|rc)\.[1-9][0-9]*)?$ ]] || exit 2
channel=$(jq -er '.channel | select(. == "preview" or . == "stable")' packages/plan.json)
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
source_channel=$channel
if jq -e .promotion "$manifest" >/dev/null; then
    source_channel=preview
    test "$(jq -er .server previous/preview.json)" = "$version"
fi
for arch in x86_64 arm64; do
    deb=amd64 rpm_arch=x86_64
    if [[ $arch == arm64 ]]; then deb=arm64 rpm_arch=aarch64; fi
    dir="indexes/apt/$channel/$deb"
    repo="indexes/rpm/$channel/$rpm_arch"
    mkdir -p "$dir" "$repo"
    sums="ferelix-server-$version-linux-$arch.sha256"
    if [[ $source_channel == "$channel" ]]; then
        (cd packages && sha256sum --check "$sums")
    else
        jq -r --arg arch "$arch" '.hashes | to_entries[] | select(.key | contains("-" + $arch + ".")) | "\(.value)  \(.key)"' \
            packages/plan.json | sort | diff -u - <(sort "packages/$sums")
    fi
    parts="indexes/parts/$channel/$arch"
    mkdir -p "$parts"
    for component in server runtime ffmpeg; do
        pkg="ferelix-$component"
        part="$parts/$component"
        if [[ $component == server ]]; then
            revision=$version
            reuse=$(jq -r '(.maintenance or .promotion)' "$manifest")
        else
            revision=$(jq -er ".$component.revision" "$manifest")
            reuse=false
            if [[ $revision != "$stamp" ]]; then reuse=true; fi
        fi
        name="$pkg-$revision-$arch"
        if [[ $reuse == true ]]; then
            # The previous index contains only metadata. The native runners
            # verified and installed the corresponding signed dependencies.
            if [[ $source_channel == "$channel" ]]; then
                test "$(jq -er .stamp "previous/$source_channel.json")" = "$(jq -er .previous "$manifest")"
            fi
            cp -r "previous/parts/$source_channel/$arch/$component" "$part"
            for file in "$name".{deb,rpm}; do
                hash=$(jq -er --arg f "$file" '.hashes[$f]' "previous/$source_channel.json")
                test "$hash" = "$(jq -er --arg f "$file" '.hashes[$f]' packages/plan.json)"
                jq --arg file "$file" --arg hash "$hash" '.hashes[$file]=$hash' "$manifest" > "$manifest.tmp"
                mv "$manifest.tmp" "$manifest"
            done
            continue
        fi
        test "$(dpkg-deb -f "packages/$name.deb" Architecture)" = "$deb"
        test "$(dpkg-deb -f "packages/$name.deb" Package)" = "$pkg"
        test "$(rpm -qp --qf '%{NAME}.%{ARCH}' "packages/$name.rpm")" = "$pkg.$rpm_arch"
        rpmsign --define '_gpg_name '"$key" --define '__gpg /usr/bin/gpg' --addsign "packages/$name.rpm"
        rpmkeys --dbpath "$GNUPGHOME/rpm" --checksig "packages/$name.rpm" | grep 'signatures OK'
        mkdir "$part"
        ln -s "$PWD/packages/$name.deb" "$PWD/packages/$name.rpm" "$part/"
        (cd "$part" && apt-ftparchive packages . > Packages && createrepo_c --no-database .)
        rm "$part/$name.deb" "$part/$name.rpm"
    done
    if [[ $source_channel == "$channel" ]]; then
        (cd packages && sha256sum ferelix-*-"$arch".{deb,rpm} > "$sums")
    fi
    while read -r hash file; do
        jq --arg file "$file" --arg hash "$hash" '.hashes[$file]=$hash' "$manifest" > "$manifest.tmp"
        mv "$manifest.tmp" "$manifest"
    done <"packages/$sums"
    cat "$parts"/*/Packages > "$dir/Packages"
    (
        cd "$dir"
        test "$(grep -c '^Package: ferelix-' Packages)" = 3
        gzip -kn Packages
        apt-ftparchive -o APT::FTPArchive::Release::Origin=Ferelix release . > "$GNUPGHOME/Release"
        mv "$GNUPGHOME/Release" .
        gpg --batch -u "$key" --clearsign -o InRelease Release
    )
    mergerepo_c --omit-baseurl --no-database -o "$repo" \
        -r "$PWD/$parts/server" -r "$PWD/$parts/runtime" -r "$PWD/$parts/ffmpeg"
    grep -q 'type="primary"' "$repo/repodata/repomd.xml"
    gpg --batch -u "$key" --armor --detach-sign "$repo/repodata/repomd.xml"
done
cp "$manifest" packages/plan.json
if jq -e .maintenance "$manifest" >/dev/null; then exit 0; fi
sed -e "s/@CHANNEL@/$channel/" -e '/^@KEY@$/r linux/repository/ferelix.asc' -e '/^@KEY@$/d' \
    linux/repository/install.sh > "packages/ferelix-install-$channel.sh"
gpg --batch -u "$key" --armor --detach-sign "packages/ferelix-install-$channel.sh"

# These are release assets only. The native repositories keep exactly three packages.
installer="packages/ferelix-installer-$channel"
test "$(dpkg-deb -f "$installer.deb" Package)" = ferelix-installer
test "$(dpkg-deb -f "$installer.deb" Architecture)" = all
test "$(rpm -qp --qf '%{NAME}.%{ARCH}' "$installer.rpm")" = ferelix-installer.noarch
rpmsign --define '_gpg_name '"$key" --define '__gpg /usr/bin/gpg' --addsign "$installer.rpm"
rpmkeys --dbpath "$GNUPGHOME/rpm" --checksig "$installer.rpm" | grep 'signatures OK'
for file in "$installer".{deb,rpm}; do
    gpg --batch -u "$key" --armor --detach-sign "$file"
    gpg --batch --verify "$file.asc" "$file"
done
