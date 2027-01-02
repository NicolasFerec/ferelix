#!/usr/bin/env bash
# Called once on x64. Both installers also work on ARM64.
set -euo pipefail
export CHANNEL=stable
if [[ $VERSION == *-* ]]; then CHANNEL=preview; fi
export REVISION=${VERSION/-/\~}
cat >dist/ferelix-desktop.list <<LIST
deb [signed-by=/usr/share/keyrings/ferelix-desktop.asc] https://repo.ferelix.app/apt/desktop/$CHANNEL/\$(ARCH) ./
LIST
cat >dist/ferelix-desktop.repo <<REPO
[ferelix-desktop]
name=Ferelix Desktop ($CHANNEL)
baseurl=https://repo.ferelix.app/rpm/desktop/$CHANNEL/\$basearch/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-ferelix-desktop
includepkgs=ferelix-desktop,ferelix-desktop-host
REPO
for format in deb rpm; do
    sed "s/@FORMAT@/$format/" linux/installer/install >dist/desktop-install
    dist/nfpm package --config linux/installer/nfpm.yml --packager "$format" \
        --target "dist/ferelix-desktop-installer-$CHANNEL.$format"
done
