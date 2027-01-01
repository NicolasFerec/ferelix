# Ferelix Android

Licensed under the [GNU General Public License v3.0 only](app/src/main/assets/GPL-3.0.txt).

Native Kotlin player for phones, tablets and Android TV, Android 9 (API 28) or newer. This client uses the
device pairing, subtitle and playback endpoints in the matching Ferelix server
and web build. The server migration `tv_video` adds optional HDR metadata.
Existing HEVC and AV1 files are re-probed on the next library scan if their
HDR metadata predates this migration.

## Build and install

Use JDK 21, the Android SDK with platform 36, and platform-tools. From this directory:

```sh
./gradlew :app:testDebugUnitTest :app:lintDebug :app:assembleDebug
adb devices
adb shell getprop ro.build.version.sdk
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n app.ferelix/.MainActivity
```

For performance measurements, use the non-debuggable, R8-optimized test APK.
It shares the app ID and test signing configuration with debug. Keep the same
debug key when switching between these variants to preserve local data.
Use this build on test devices only.

```sh
./gradlew :app:assembleOptimized
adb install -r app/build/outputs/apk/optimized/app-optimized.apk
```

For instrumentation use a disposable TV emulator. Gradle installs and removes
the app during the test, which can remove its saved login.

```sh
emulator @Ferelix_Android_TV_API_36 -no-snapshot -read-only
# In another terminal, with the emulator as the only connected device
./gradlew :app:connectedDebugAndroidTest
```

The Android workflow runs unit tests and lint on pull requests that change
`clients/android/**`, excluding Markdown files. Build test APKs locally using
the commands above. Keep the same debug keystore to update a test installation
in place. The [release workflow](../../docs/releases.md) signs published APKs
with the release key.

## Connect

On phones and tablets, enter a password or choose **Continue in browser** to reuse an existing web session. Approve the named device and return to Ferelix. Use the same origin as the web client (including the port). During development, enter the Vite URL with its API proxy. Phone sign-in requires a server that accepts the `android` device type.

Use the bottom tabs for navigation. Tap the video to show or hide controls, double-tap the left or right half to seek ten seconds, or drag the timeline. Rotate the device without restarting playback.

### Android TV pairing

Select a discovered server or enter its full URL, including any public port.
For a local emulator, use `http://10.0.2.2:8005` for the development API and
enter the displayed code on the signed-in web client at `/tv`. When the server
also serves the web build, scan the QR code from a phone that can reach the
same URL. Authorize only your own device. Codes expire in five minutes and
are cleared by a server restart. Alternatively choose **Password** on the
pairing screen and enter your username and password.

### Accounts

Use **Switch account** in the avatar menu to choose or add accounts from the
same server. You can save up to five accounts in the order you add them.
The last account used receives focus without changing the order.
On a touchscreen, press and hold an account, choose **Reorder**, then tap its destination. On TV, hold **OK** on a profile and choose **Reorder** to move it with the left and right arrows.
Press **OK** to save the order on this TV or **Back** to cancel.
Choose **Remove from this device** and confirm to sign out that account on this device.
Adding it again puts it last.
**Automatic login** is local to this device. Use **Connected devices**
in the app or on the Web to revoke one account on a particular installation.

Use HTTPS on untrusted networks. HTTP is supported for trusted LAN deployments.
Each account has a separate refresh token encrypted with Android Keystore.
Access tokens stay in memory. All Android sign-in methods grant viewer access,
including when the account belongs to an administrator.

## LAN discovery

On phones and TV the server picker sends an IPv4 broadcast to UDP 45821.
Enable LAN discovery in the setup wizard or remote access settings. For Docker
publish `45821:45821/udp` on the private network. The [Unraid template](../../docker/unraid-template.xml) includes this mapping. For an existing installation, add the UDP mapping manually. An external proxy requires
its public HTTPS base URL for discovery. See [server settings](../../docs/remote-access.md).
The client requires a matching request nonce and shows the destination before sign-in.

In local HTTP mode DNS-SD also advertises `_ferelix._tcp.local.` over IPv4. Set `FERELIX_MDNS_PORT` to
the reachable HTTP port to enable announcements in the API process. Set
`FERELIX_MDNS_ADDRESS` to the LAN IPv4 address on multi-interface hosts.
Only advertise local HTTP when it is reachable on the LAN.

For older mDNS-only clients on Linux Docker bridge deployments, leave the API on its bridge.
Run the optional announcer on the Linux host's network with its actual LAN
address and published port, using the image containing these changes:

```sh
FERELIX_MDNS_ADDRESS=192.168.1.10 FERELIX_MDNS_PORT=8659 \
  docker compose -f ../../docker/compose.discovery.yml up -d
```

Only the announcer uses host networking. It has no database or volume mounts.
The TV and host need multicast connectivity on UDP 5353. Manual URLs work
across routed subnets and networks that block multicast.

## Playback checks

Use the directional pad to browse, OK to open controls, left/right to seek
when controls are hidden, and Back to dismiss panels and leave playback.
Select the avatar to sign out or open Settings. Adjust subtitle
preferences and frame rate matching, then use Close or Back to return.

Validate HDMI audio, real-time 4K decoding, HDR output and display mode changes
on physical hardware. The instrumentation test report lists decoder declarations,
not measured performance. Dolby Vision and HDR10+ identification depends on
side data exposed by ffprobe. The player can request a compatible base layer
but does not reconstruct enhancement layers. ASS/SSA uses ass-media/libass
and embedded Matroska fonts. During HLS the client requests the original
styled track and bounded font attachments with the playback credential.
