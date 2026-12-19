# Ferelix Server on Linux

The x86-64 and ARM64 packages include the web client, embedded CPython and SQLite, locked Python dependencies, FFmpeg and ffprobe. Use a systemd host with glibc 2.35 or newer. Tests cover Debian 13, Ubuntu 24.04 and Fedora 43 in containers. GPU drivers, access to media directories and any network mounts belong to the host. There is no desktop session requirement.

## Install

Download the package for your distribution and its Linux checksum file from the same server release. Replace the sample version with the one you downloaded. A checksum detects corruption, but does not authenticate a publisher. These packages have no distribution signature yet.

```sh
version=0.1.0-alpha.2
arch=$(uname -m)
if [ "$arch" = aarch64 ]; then arch=arm64; fi
sha256sum --check --ignore-missing "ferelix-server-$version-linux-$arch.sha256"

# Debian / Ubuntu
sudo apt install "./ferelix-server-$version-$arch.deb"

# Fedora
sudo dnf install "./ferelix-server-$version-$arch.rpm"
```

The service starts on installation and at boot. Create the first administrator at <http://127.0.0.1:8659> on the server. For a headless server, run `ssh -L 8659:127.0.0.1:8659 user@server` and open that URL on your PC. Other clients are refused until setup completes. By default the service listens on IPv4 and announces itself over mDNS after setup. It makes no firewall or router changes. Restrict HTTP to trusted networks. See [HTTPS access](../docs/remote-access.md) for remote access.

Configure the address, port and discovery in `/etc/ferelix.conf`, then run `sudo systemctl restart ferelix`. Check startup with `systemctl status ferelix` and `journalctl -u ferelix`. Give the dedicated `ferelix` user read and directory traversal permissions for libraries. Grant write access only where needed for NFO export. Mount NAS shares on the host. The installer adds the account to existing video and render groups. After changing group membership, restart the service.

## Desktop integration

On KDE Plasma, choose **Multimedia → Ferelix Server** to open the web interface in your default browser. The launcher uses `xdg-open` from the desktop session and reads the IP address and port in `/etc/ferelix.conf`. Use a numeric address or `localhost`. Closing the browser leaves the system service running. Headless installations do not require a desktop.

Both packages ship AppStream metadata for software centers such as Discover. Visibility and removal depend on the distribution’s package backend and metadata cache. If Ferelix is missing from the installed applications, use the package manager commands below.

## Updates and removal

Install a newer package using the same command. APT and DNF compare native package versions. Preview versions use a tilde so that the final version sorts after the corresponding previews. If playback or another write is in progress, the package transaction can fail before replacing files. Retry after playback ends. The guard applies to package upgrades, not an explicit service stop or removal.

An upgrade restarts a previously running service and preserves a stopped service. Review any configuration merge prompts. State lives under `/var/lib/ferelix`, separately from the program in `/opt/ferelix`. The launcher backs up an existing versioned SQLite database to `pre-migration.db` before applying schema changes. Keep your own backup of the full state and configuration before upgrading. There is no automatic rollback.

GitHub release files alone do not configure an APT or DNF repository. There is no built-in updater. For system-managed updates, publish signed APT repository metadata and a signed RPM repository with signed packages, then configure the desired repository on the host. See [apt-secure](https://manpages.debian.org/trixie/apt/apt-secure.8.en.html) and [DNF upgrade](https://dnf5.readthedocs.io/en/latest/commands/upgrade.8.html).

Remove with `sudo apt remove ferelix-server` or `sudo dnf remove ferelix-server`. The service stops and the account and application state remain. RPM can save edited configuration as `/etc/ferelix.conf.rpmsave`.

## Build and test

Use the repository toolchain on native x86-64 or ARM64 Linux. The build reads the server from Git HEAD and the built web client from the working tree. Use a clean checkout. The build downloads pinned nFPM and Jellyfin FFmpeg archives and verifies their SHA-256 digests.

```sh
nvm use
uv python install "$(cat .python-version)"
pnpm --dir clients/web install --frozen-lockfile
pnpm --dir clients/web build
linux/build.sh 0.1.0-alpha.1
linux/build.sh 0.1.0-alpha.2
linux/test.sh deb 0.1.0-alpha.1 0.1.0-alpha.2
DEB_BASE=ubuntu:24.04 linux/test.sh deb 0.1.0-alpha.1 0.1.0-alpha.2
linux/test.sh rpm 0.1.0-alpha.1 0.1.0-alpha.2
```

Packages and checksums are written to `linux/out/`. The lifecycle tests require Podman with systemd support. They create disposable containers and never install packages on the host. The manual Linux workflow runs both package formats before staging artifacts. Only the server release workflow with the Linux option selected publishes them.
