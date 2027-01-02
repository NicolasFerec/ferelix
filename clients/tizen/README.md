# Ferelix for Samsung TV

See [Compiler, signer et installer Ferelix sur une TV Samsung](../../docs/tizen/README.md) for the Windows and Linux user guide.
The widget targets Samsung TV 6.5+ (Chromium 85) and uses the Web TV HTML player for both direct files and HLS.
The JS and CSS bundle is local. No hosted web client is required for password sign-in.

Run these commands from the repository root with the Node and pnpm versions pinned by the monorepo.

```bash
nvm use
pnpm --dir clients/web install --frozen-lockfile
pnpm --dir clients/tizen install --frozen-lockfile
pnpm type-check:tizen
pnpm test:tizen
pnpm build:tizen --no-zip
pnpm dev:tizen
```

Open http://localhost:5190 for the Samsung shell and server picker. Playback here requires the Samsung APIs. For HTML5 and HLS.js playback, start the Web client with `pnpm dev` and open http://localhost:5187/?mode=tv with a Web account. The shared OpenAPI types come from the web client. Run `pnpm sync:api` after server contract changes.

`pnpm build:tizen --no-zip` generates the installable source folder `clients/tizen/dist`.
Omit `--no-zip` to also create an unsigned archive under `clients/tizen/build` with Info-ZIP.
Set `TIZEN_VERSION` when testing an upgrade. Only the release workflow publishes the ZIP.

## TV navigation

The widget mounts [Web TV](../web/src/main.ts). Keep screens, shared state, account flows, playback sessions and translations under `clients/web`. Only the entry point, remote key mapping, device profile and packaging belong here. Press Left at the first tile to expand the sidebar. Right or Back restores the original tile.

With both dependency sets installed, run `pnpm --dir clients/web exec playwright install chromium --only-shell` and `pnpm visual:tizen`. This checks the Web mode and built widget against the offline catalogue. The wrapper test simulates Samsung key codes and plays a silent video in Chromium. See [visual verification](../../design/verification.md) for scope.

## Experimental LAN discovery

The widget probes the worker bindings used by Samsung’s [Tizen Sockets Extension](https://developer.samsung.com/smarttv/develop/extension-libraries/webassembly/tizen-sockets-extension/tizen-sockets-extension.html) in SDK 1.39.4.7. Direct JS bindings are firmware-dependent. The worker enables SO_BROADCAST where available and sends a FERELIX/1 challenge to 255.255.255.255 on UDP 45821. The shared parser requires the same nonce and a private or link-local sender. It accepts either an HTTPS base URL or the sender’s IPv4 address with an HTTP port. Independently, the worker sends a PTR query from an ephemeral UDP port and expects a legacy unicast answer containing PTR, SRV and matching IPv4 records. The shared Web service parses the response. No subnet scan or automatic sign-in occurs. The offline test covers broadcast-only HTTPS discovery, a Python zeroconf response without broadcast support, and manual entry without sockets. On hardware, check that the server appears, verify its address and try pairing separately.

## Samsung tests

- In TV Web Simulator, open the compiled `dist/index.html`. Use the simulator remote. For SDK 10.0.6 on Linux, if the simulator itself reports `Cannot find module 'hls'`, expose the repository's installed hls.js package under the simulator’s `node_modules/hls`. The packaged app bundles HLS.js from the Web client.
- Use Emulator Manager to create a Samsung TV VM. Run `sdb devices` to identify its serial. In the VM use the host alias `10.0.2.2` instead of localhost. The [Samsung certificate policy](https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/tv-emulator/application-install-policy.html) also applies to the emulator. Include the emulator DUID in your Samsung TV profile.
- For a real TV, follow the user guide and run `pnpm install:tizen --tv 192.168.1.50 --profile Ferelix` after building. This signs, installs and launches the widget on the specified device.

For emulator testing with the example serial below, run from the root:

```bash
export PATH="$HOME/tizen-studio/tools:$HOME/tizen-studio/tools/ide/bin:$PATH"
QT_QPA_PLATFORM=xcb "$HOME/tizen-studio/tools/emulator/bin/em-cli" launch -n FerelixTV
sdb devices
work=$(mktemp -d)
cp -R clients/tizen/dist "$work/widget"
tizen package -t wgt -s Ferelix -o "$work" -- "$work/widget"
tizen install -s emulator-26101 --name Ferelix.wgt -- "$work"
tizen run -s emulator-26101 -p FerelixTV1.Ferelix
```

Verify password and QR login, revocation, navigation and focus restoration, movie and episode resume, next episode, seeking while paused, subtitles, alternate audio and quality changes. Confirm the dashboard releases the encoder on exit. On physical hardware also test HEVC, AV1, HDR10/HDR10+, AC3/EAC3 and DTS fallback. Reinstall a newer build with the same author and verify launch and account state.
