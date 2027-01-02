# Ferelix Desktop

Windows 11 and Linux share the same Vue application. Tauri uses WebView2 or WebKitGTK. The Rust host serves the local UI and proxies API requests to one selected server. A dedicated thread owns libmpv. Windows and X11 place Vue controls above native video. On Wayland mpv owns its Vulkan window and native controls while the main window retains Vue playback controls. Desktop omits server setup and administration.

## Run locally

Install stable Rust, the repository Node and pnpm versions, and the Tauri 2 build prerequisites. On Ubuntu install libwebkit2gtk-4.1-dev, librsvg2-dev and libmpv2. Windows needs MSVC and WebView2. Windows uses the [stock mpv builds from 20261108](https://github.com/shinchiro/mpv-winbuild-cmake/releases/tag/20261108), matching the [Jellyfin Desktop x64 build](https://github.com/jellyfin/jellyfin-desktop/blob/0870bdcbbb54a0cf9dc6fb1daf52cdbb6c8667ae/.github/workflows/build-windows.yml). The script checks each archive against its pinned SHA-256 digest.

The x64 installer includes both x86_64-v3 and baseline x86_64 in the decoder update block. The Windows host and Rust experiments prefer libmpv-v3.dll when AVX2 is available and fall back to libmpv-2.dll if loading fails. ARM64 uses the native aarch64 DLL from the same release. UI-only updates reuse the decoder block.

```sh
nvm use
pnpm --dir clients/web install --frozen-lockfile
cd clients/desktop
npm ci
node build.mjs
cargo build --manifest-path src-tauri/Cargo.toml --locked
# Windows PowerShell only
# ./windows-mpv.ps1 -Destination src-tauri/target/debug
src-tauri/target/debug/ferelix-desktop
```

Choose a LAN result or enter a server address. The client remembers one server and uses the existing Ferelix account selector. Changing server clears local accounts and preferences. Audio passthrough is off by default. Enable it in settings before opening a file on a compatible receiver.

## Verify

```sh
node --test tests/*.test.cjs
cargo test --manifest-path src-tauri/Cargo.toml --locked
cargo build --manifest-path src-tauri/Cargo.toml --features visual --locked
node build.mjs --fixtures
node capture.mjs
```

The capture uses a temporary profile and a loopback fixture server. Install webkit2gtk-driver for Linux. The Windows capture uses WebView2 remote debugging on a temporary local port. Run on a test desktop. Rebuild without the visual feature for regular use. To test the actual decoder on Linux in a graphical session, generate a silent media fixture and pass its path to the harness.

```sh
ffmpeg -f lavfi -i testsrc2=size=480x270:rate=25 -f lavfi -i anullsrc -t 15 -c:v libx265 -preset ultrafast -c:a aac direct.mkv
FERELIX_TEST_MEDIA="$PWD/direct.mkv" node capture.mjs
```

The harness assumes an independent, non-sensitive test file with video stream 0 and audio stream 1. It checks the playback credential, active video output width, time progression, pause, seek and resume. The fixture supplies a DirectPlay decision. Validate real negotiation separately with the server, including audio changes, subtitles, a quality limit and decoder failure. Check the actual display signal and audio output for HDR and passthrough. XWayland and SDR compositors can limit output to tone-mapped SDR.

## Distribution

Use **Publish release** with product **desktop**. The first release requires the same signing environments as the server and deployment of the updated [repository redirects](../../linux/repository/README.md). Never distribute installers built with disposable test keys.

Windows uses a per-user EXE. The updater checks at startup, reuses matching blocks of the cached installer, verifies the signed manifest and reconstructed installer, and installs on exit. The EXE and manifests belong to a separate desktop release. The assets ending in .bin are internal to the updater.

Linux uses the existing repository public key and separate client indexes. After the first desktop publication, choose stable or preview. Verify the key against the repository before configuring APT or DNF. Use a recent distribution providing libmpv ABI 2 and WebKitGTK 4.1.

```sh
# Debian / Ubuntu, from a trusted checkout
sudo install -m 644 linux/repository/ferelix.asc /usr/share/keyrings/ferelix-desktop.asc
echo "deb [signed-by=/usr/share/keyrings/ferelix-desktop.asc] https://repo.ferelix.app/apt/desktop/stable/$(dpkg --print-architecture)/ ./" | sudo tee /etc/apt/sources.list.d/ferelix-desktop.list
sudo apt update
sudo apt install ferelix-desktop
```

For Fedora, copy linux/repository/ferelix.asc into /etc/pki/rpm-gpg/RPM-GPG-KEY-ferelix-desktop and put the following in /etc/yum.repos.d/ferelix-desktop.repo. Install with `sudo dnf install ferelix-desktop`.

```ini
[ferelix-desktop]
name=Ferelix Desktop
baseurl=https://repo.ferelix.app/rpm/desktop/stable/$basearch/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-ferelix-desktop
includepkgs=ferelix-desktop,ferelix-desktop-host
```

Replace stable with preview to opt in. APT and DNF resolve the Vue interface and the Tauri host separately. Distribution packages provide libmpv and determine the available codecs.

## Remove the Linux client

Close the player and choose **Uninstall Ferelix Desktop** in the applications menu. Confirm and authenticate to remove the UI and native host. Accounts, preferences and the server are kept. **Uninstall Ferelix Server** is a separate action that leaves the player installed.

From a terminal, use `sudo apt remove ferelix-desktop ferelix-desktop-host` or `sudo dnf remove ferelix-desktop ferelix-desktop-host`.
