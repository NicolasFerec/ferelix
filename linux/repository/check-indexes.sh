#!/usr/bin/env bash
# Consumer smoke test with isolated APT and Fedora DNF caches, no host install.
set -euo pipefail
version=${1:?version}
channel=$(jq -er '.channel | select(. == "preview" or . == "stable")' packages/plan.json)
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
chmod 755 "$dir"
mkdir -p "$dir/lists/partial"
for arch in amd64 arm64; do
    echo "deb [arch=$arch signed-by=$PWD/indexes/keys/ferelix.asc] file:$PWD/indexes/apt/$channel/$arch ./" > "$dir/test.list"
    opts=(-o "Dir::Etc::sourcelist=$dir/test.list" -o Dir::Etc::sourceparts=- -o "Dir::State::lists=$dir/lists" -o "APT::Architecture=$arch")
    apt-get "${opts[@]}" update --error-on=any
    for component in ffmpeg runtime; do
        revision=$(jq -er ".$component.revision" "indexes/$channel.json")
        apt-cache "${opts[@]}" show "ferelix-$component" | grep -Fx "Version: $revision-1"
    done
    apt-cache "${opts[@]}" show ferelix-server | grep -Fx "Version: ${version/-/\~}-1"
done
for arch in x86_64 aarch64; do
    docker run --rm --network none -v "$PWD/indexes:/indexes:ro,z" -v "$PWD/packages:/packages:ro,z" fedora:43 \
        bash -ec '
          rpm --import /indexes/keys/ferelix.asc
          if [[ -f /packages/ferelix-installer-stable.rpm && ! -f /packages/ferelix-server-"$4"-"$2".rpm ]]; then
              rpmkeys --checksig /packages/ferelix-installer-stable.rpm
          else
              rpmkeys --checksig /packages/*-"$2".rpm
          fi
          dnf -y --forcearch="$1" --disablerepo="*" --repofrompath=ferelix,file:///indexes/rpm/"$3"/"$1" \
              --enablerepo=ferelix --setopt=ferelix.repo_gpgcheck=1 --setopt=ferelix.gpgkey=file:///indexes/keys/ferelix.asc \
              repoquery --available --queryformat "%{name} %{version}-%{release}\n" "ferelix-*"
        ' _ "$arch" "${arch/aarch64/arm64}" "$channel" "$version" > "$dir/rpms"
    grep -F "ferelix-server ${version/-/\~}-1" "$dir/rpms"
    for component in ffmpeg runtime; do
        revision=$(jq -er ".$component.revision" "indexes/$channel.json")
        grep -Fx "ferelix-$component $revision-1" "$dir/rpms"
    done
done
