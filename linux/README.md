# Ferelix Server on Linux

The x86-64 and ARM64 packages include the web client, embedded CPython and SQLite, locked Python dependencies, FFmpeg and ffprobe. Use a systemd host with glibc 2.35 or newer. Tests cover Debian 13, Ubuntu 24.04 and Fedora 43 in containers. GPU drivers, access to media directories and any network mounts belong to the host. There is no desktop session requirement.

## Install

The Linux release has three native packages. `ferelix-server` contains the server and web client. It depends on `ferelix-runtime` (CPython, SQLite and Python libraries) and `ferelix-ffmpeg` (Jellyfin FFmpeg and ffprobe). The two dependencies can receive updates without replacing the server.

### Desktop

Download **ferelix-installer-stable.deb** for Debian or Ubuntu, or **ferelix-installer-stable.rpm** for Fedora from the [server release](https://github.com/NicolasFerec/ferelix/releases). Use the **preview** installer only when opting into preview updates. The channel in the installer filename determines the update stream, even for an alpha published as Latest. Each format works on both x86-64 and ARM64.

1. Open the downloaded file with the system software center, select **Install** and authenticate. A desktop supporting local DEB/RPM installation is required.
2. Keep the computer online. The software center installs the small setup package first. A systemd job downloads about 150 MB from the selected signed repository and installs the latest server, runtime and FFmpeg.
3. The active local desktop shows preparation, package installation and server startup. Closing this window leaves installation running. Reopen **Ferelix Setup** to follow progress or retry after a failure. A retry may require administrator authorization.
4. Choose **Open Ferelix** once the server responds, or open **Ferelix Server** from the applications menu later to create your administrator account.

The installer is for a fresh installation. It will not switch an existing server to another channel. The server owns the permanent update configuration. Removing the server does not automatically reinstall it.

### Headless

Download **ferelix-install-stable.sh** or **ferelix-install-preview.sh** from the corresponding server release and inspect it. The installer uses a temporary repository with an embedded public key to resolve all three packages.

For example, to check the detached signature using the [public key](repository/ferelix.asc) and install preview:

```sh
gpg --show-keys ferelix.asc  # compare the fingerprint below before trusting it
gpg --dearmor < ferelix.asc > ferelix.gpg
gpgv --keyring ./ferelix.gpg ferelix-install-preview.sh.asc ferelix-install-preview.sh
sudo bash ferelix-install-preview.sh
```

The standalone server DEB or RPM requires its two dependencies to be available already. Alpha.1 and alpha.2 predate the split and repository registration. These instructions target fresh installations.

The service starts on installation and at boot. Create the first administrator at <http://127.0.0.1:8659> on the server. For a headless server, run `ssh -L 8659:127.0.0.1:8659 user@server` and open that URL on your PC. Other clients are refused until setup completes. By default the service listens on IPv4 and supports local discovery after setup. Allow UDP 45821 for discovery and UDP 5353 for local HTTP mDNS on trusted networks only. Ferelix makes no firewall or router changes. Restrict HTTP to trusted networks. See [HTTPS access](../docs/remote-access.md) for remote access.

In **Administration → General**, turn **Start Ferelix when the computer starts** on or off. The desktop tray exposes the same systemd setting and may prompt for administrator authorization. Changes leave the running server and playback untouched. If startup is off, use the tray or `sudo systemctl start ferelix` after reboot. The tray comes from the desktop installer package, so update that package too if an older tray lacks the option.

Configure the address, port and discovery in `/etc/ferelix.conf`, then run `sudo systemctl restart ferelix`. Check startup with `systemctl status ferelix` and `journalctl -u ferelix`. Give the dedicated `ferelix` user read and directory traversal permissions for libraries. Grant write access only where needed for NFO export. Mount NAS shares on the host. The installer adds the account to existing video and render groups. After changing group membership, restart the service.

## Desktop integration

On KDE Plasma, choose **Multimedia → Ferelix Server** to open the web interface in your default browser. The launcher uses `xdg-open` from the desktop session and reads the IP address and port in `/etc/ferelix.conf`. Use a numeric address or `localhost`. Closing the browser leaves the system service running. Headless installations do not require a desktop.

The desktop installer also supplies a per-user indicator at installation and login. KDE Plasma displays the icon in its system tray. On GNOME, enable [AppIndicator support](https://extensions.gnome.org/extension/615/appindicator-support/) for a panel icon. When no indicator host is available, a desktop notification offers actions instead. The installer does not change Shell extensions. If the desktop cannot start the assistant automatically, open **Ferelix Setup** from the applications menu.

Use the tray menu to check the service state, open the web interface, start or stop the service, or uninstall. Stopping asks for confirmation because playback will end. Hiding the icon leaves the service running. Removing only the installer package removes the desktop assistant, autostart and removal shortcut while keeping the server. Headless installations do not install these desktop dependencies.

Both packages ship AppStream metadata for software centers such as Discover. Visibility and removal depend on the distribution’s package backend and metadata cache. If Ferelix is missing from the installed applications, use the package manager commands below.

## Updates and removal

Preview receives both stable releases and pre-releases. Installing a stable update through APT or DNF preserves the preview source for future updates. Stable receives stable releases only. APT and DNF compare native package versions. Preview versions use a tilde so that the final version sorts after the corresponding previews. If playback or another write is in progress, the package transaction can fail before replacing files. Retry after playback ends. The guard applies to package upgrades, not an explicit service stop or removal.

An upgrade restarts a previously running service and preserves a stopped service. Review any configuration merge prompts. State lives under `/var/lib/ferelix`, separately from the program in `/opt/ferelix`. The launcher backs up an existing versioned SQLite database to `pre-migration.db` before applying schema changes. Keep your own backup of the full state and configuration before upgrading. There is no automatic rollback.

New release packages install a repository for their own architecture. The release workflow explicitly selects **preview** or **stable**. When an existing preview is promoted, the stable installer registers the stable repository after installing the original signed packages. Keep one channel per host. The bootstrap script is intended for first installation only.

Use `sudo apt update && sudo apt upgrade` or `sudo dnf upgrade`. DNF may prompt to trust the signing key. Verify its fingerprint against [the public key](repository/ferelix.asc) before accepting.

```text
E37F B99A 3621 FDCE 45F2  101F 80D8 4039 7454 BE70
```

APT verifies the signed index and package checksums. DNF verifies both metadata and RPM signatures. Unattended installation depends on your system policy. Ferelix does not change it. See [repository publication](repository/README.md).

Select **Uninstall Ferelix Server** in the applications menu or tray to remove the assistant, server, runtime and FFmpeg. Confirm and authenticate when prompted. This stops active sessions and preserves the database, accounts and media.

For a headless installation, remove with `sudo apt remove ferelix-server ferelix-runtime ferelix-ffmpeg` or `sudo dnf remove ferelix-server ferelix-runtime ferelix-ffmpeg`. The service stops and the account and application state remain. RPM can save edited configuration as `/etc/ferelix.conf.rpmsave`.

## Build and test

Use the repository toolchain on native x86-64 or ARM64 Linux. The build reads the server from Git HEAD and the built web client from the working tree. Use a clean checkout. The build downloads pinned nFPM and Jellyfin FFmpeg archives and verifies their SHA-256 digests.

```sh
nvm use
uv python install "$(cat .python-version)"
pnpm --dir clients/web install --frozen-lockfile
pnpm --dir clients/web build
export GITHUB_REPOSITORY=NicolasFerec/ferelix
GITHUB_OUTPUT=/dev/null python3 linux/plan.py 0.1.0-alpha.3 preview
linux/build.sh 0.1.0-alpha.3
(cd linux && bash installer/build.sh 0.1.0-alpha.3)
linux/test.sh deb 0.1.0-alpha.3
DEB_BASE=ubuntu:24.04 linux/test.sh deb 0.1.0-alpha.3
linux/test.sh rpm 0.1.0-alpha.3
```

Planning requires an authenticated GitHub CLI, uv and jq. The desktop installer tests also use GnuPG, apt-utils, rpm and createrepo-c to build a disposable signed repository. Use a clean checkout. Packages and checksums are written to `linux/out/`. The standalone installer builds are in `linux/cache/installer/`. The lifecycle tests require Podman with systemd support. They create disposable containers and never install packages on the host. The manual Linux packaging workflow produces unsigned test artifacts.
