# Appended only to the server pre-install hook. Package managers replace the
# repository file during unpack, even when the update came from preview.
rm -f /run/ferelix-preview
if grep -Fqs 'URIs: https://repo.ferelix.app/apt/preview/' /etc/apt/sources.list.d/ferelix.sources ||
    grep -Fqs 'baseurl=https://repo.ferelix.app/rpm/preview/' /etc/yum.repos.d/ferelix.repo; then
    touch /run/ferelix-preview
fi
