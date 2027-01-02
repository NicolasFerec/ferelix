# Ferelix Server on Windows 11 x64 and ARM64

This is a native, per-machine installation. Users do not need Docker, a separate Python environment, or FFmpeg.

The installer temporarily extracts its own Python distribution under Inno Setup’s private directory to run `prepare.py` before using the destination. The service, notification icon and scheduled updater all run `pythonw.exe -I -B -m ferelix_host` from the active version. The service supervises a separate server process. The v1 update format retains its original third marker (`dotnet`) for compatibility with existing caches and clients. That slot now contains Python source and the icon. No .NET runtime is bundled.

## First use

1. Run the installer as an administrator. Choose a dedicated directory under a protected local parent, the HTTP port (8659 by default) and private network access. The service runs automatically as `NT SERVICE\Ferelix`, even when nobody is logged in.
2. Open Ferelix from Start or the notification area. Create the first administrator on the server PC at [the local address](http://127.0.0.1:8659/). Before setup, the server refuses remote requests. Private network mode adds inbound Windows Firewall rules for HTTP, mDNS (UDP 5353) and discovery (UDP 45821) for the local subnet on private profiles and announces the server after setup. It does not configure your router. See the [setup wizard](../docs/server-setup.md) and [optional HTTPS access](../docs/remote-access.md) guides.
3. Grant the service account read and traverse permissions on media directories. Grant write access only where NFO export is desired. Keep libraries outside the installation and application-data directories. Use UNC paths such as `\\nas\video\Films` instead of mapped drives. To remember credentials, open the library directory browser on the server PC via localhost, enter the UNC path, test the connection and save it. Windows DPAPI protects saved credentials in the service account context. Use the same NAS identity across shares on a single server.
4. Use **Open Ferelix** to open the browser. **Close Ferelix** stops the service and exits the tray after confirming any active sessions. Service control may require elevation. Reopen from Start to restart it.

Use **Administration → General → Start Ferelix when the computer starts** or **Start Ferelix at boot** in the tray. Both change the service startup type without stopping the server. Windows may request elevation from the tray. Updates preserve this setting. With automatic startup off, use the Start menu to start the server after reboot.

The database, settings, service logs and caches live under `%ProgramData%\Ferelix`. Uninstall keeps them by default. Interactive removal offers a separate purge. Back up these directories before testing pre-release builds. DPAPI-protected passwords are machine and identity specific.

## Updates

Under General settings, administrators can enable automatic installation or check for updates manually. A fresh stable installation follows stable releases only. Installing an alpha, beta or RC subscribes the machine to Preview, which includes newer stable releases. Both scheduled and user-requested updates keep this subscription across stable builds. Running a stable installer manually selects stable unless you pass `/Preview=1`. The GitHub prerelease flag and version suffix must agree.

**Existing preview installations through alpha.16** need one preview containing the new updater or a manual upgrade with the newer stable installer and `/Preview=1`. Older updaters cannot discover stable releases on their own. The updater never rolls back the database.

The privileged task checks for instructions every minute. Scheduled release checks are spaced 12 hours apart. Installing automatically is on by default and waits for idle playback. The service blocks new playback during handover. It verifies the manifest against the embedded RSA public key, then checks the exact file name, version, byte count, SHA-256 and, when required, Authenticode trust before starting the installer.

Updates are incremental on the network. The installer saves one compressed copy of itself in `updates\base.bin` under the protected installation directory. The signed release manifest lists the length and SHA-256 of each block in order. Setup, FFmpeg, Python (including dependencies), the Python host and the application occupy separate blocks. The updater reuses matching blocks, downloads changed ones and checks the reconstructed installer byte for byte against the signed digest before any Authenticode validation. The size in settings estimates the download. Missing cache or a legacy manifest means a full installer download. Corrupt downloads fail the update.

The `windows-x64-*.bin` and `windows-arm64-*.bin` release assets are for the updater only. For manual installation download the official `.exe`.

Each release still builds and tests the full standalone installer. For FFmpeg, Python and the host, the workflow looks for an uploaded block with the same architecture, slot, size and SHA-256 among the 100 most recent GitHub releases on the same channel. The signed manifest records the source version for each match. Only changed or missing runtime blocks are uploaded alongside the setup and application blocks. A missing digest or unavailable history causes a fresh upload. Clients prefer the local cache, then fetch the named block directly from the source release. If an older asset has been removed (404 or 410), the client verifies and uses the full current installer. Corrupt blocks still fail the update.

Keep enough free space for the cached installer, the reconstructed installer and the new version alongside the previous one. Removing the cached copy when the update task is idle only affects the next download.

Versioned folders allow the installer to switch back to the previous service if startup fails. After stopping the service it saves SQLite to `backups\pre-update.db`. The update task checks for an unfinished switch in `HKLM\Software\Ferelix` and retries recovery. Check `logs\service.log` and `logs\ferelix.log` in the data directory when investigating startup failures.

## Build and verification

Use a disposable elevated Windows x64 or ARM64 environment with the repository's pinned Node, pnpm, Python and uv and Inno Setup 6. See [the Windows workflow](../.github/workflows/windows.yml) for the exact commands. The test scripts create and remove a real service and require a clean machine. Do not run them on an existing Ferelix installation.

Set `WINDOWS_ARCH` to `x64` or `arm64` to match the runner. The updater selects the manifest for the installed host architecture.

The package uses the embedded CPython distribution, hash-checked Windows wheels from the server lockfile, the built web client and a pinned Jellyfin FFmpeg archive. Update archive checksums explicitly when changing versions. Keep the corresponding sources and licensing notices available alongside any public distribution.

## Release gate

Run **Windows Server** manually to test both architectures without uploading an installer. Enable **migrate_alpha5** to start with the published, checksum-pinned alpha 5 instead of a fresh installation. Both paths test a second incremental upgrade, rollback and uninstall. Packaging tests do not run automatically on pull requests. **Publish release** includes Windows by default for server releases and pre-releases from main. Before publishing, restrict the GitHub environment `windows-release` to approved main deployments. Configure its secrets:

- **Required** · `WINDOWS_UPDATE_KEY` holds the independent RSA private key in PEM format (at least 3072 bits). Keep the key stable and backed up. Existing installations trust its public key. Release builds fail without it.
- **Optional pair** · `WINDOWS_PFX` holds a base64-encoded Authenticode signing identity with a publicly trusted chain. `WINDOWS_PFX_PASSWORD` unlocks the PFX. Set both or neither. Partial configuration or a failed signature stops the build.

Without the pair, Windows may show an unknown publisher warning or block execution. Obtain the initial installer from the official release. The updater always verifies the signed manifest and installer digest. The installed version and the verified manifest must both explicitly allow an installer without Authenticode. Once a signed build is installed, subsequent automatic upgrades require Authenticode too.

Authenticode requires the Windows SDK, a trusted timestamp and a valid signature. If the certificate provider requires a hardware token or cloud signing, replace the PFX adapter before using it. Manual test builds use disposable update keys and must never be published. Check the tray and UAC in an interactive Windows 11 session, SMB reconnection after reboot, hardware transcoding on Intel, NVIDIA and AMD, and a complete signed update from the previous release before general distribution.
