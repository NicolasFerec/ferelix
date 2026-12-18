# Ferelix Android TV

Licensed under the [GNU General Public License v3.0 only](app/src/main/assets/GPL-3.0.txt).

Native Kotlin TV player, Android 9 (API 28) or newer. This client uses the
TV pairing, subtitle and playback endpoints in the matching Ferelix server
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
adb shell am start -n com.ferelix.tv/.MainActivity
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

The Android TV workflow runs unit tests and lint on pull requests that change
`clients/android-tv/**`, excluding Markdown files. Only pushes to `main`
matching the same paths also build and upload both APKs after checks pass.
Use `ferelix-android-tv-optimized-…` for normal TV testing and
`ferelix-android-tv-debug-…` for debugging. Both artifacts expire after 14 days.
For repeatable main builds, set the repository secret
`ANDROID_TV_DEBUG_KEYSTORE_BASE64` to a base64-encoded dedicated standard Android
debug keystore (alias androiddebugkey, both passwords android). Never use a
release keystore. Without this secret, each build uses an ephemeral key. Android
requires the same signing key to update an installed package in place.

## Connect

Select a discovered server or enter its full URL, including any public port.
For a local emulator, use `http://10.0.2.2:8005` for the development API and
enter the displayed code on the signed-in web client at `/tv`. When the server
also serves the web build, scan the QR code from a phone that can reach the
same URL. Authorize only your own device. Codes expire in five minutes and
are cleared by a server restart. Alternatively choose **Password** on the
pairing screen and enter your username and password.

Use **Switch account** in the avatar menu to choose or add accounts from the
same server. You can save up to five accounts in the order you add them.
The last account used receives focus without changing the order.
Hold **OK** on a profile and choose **Reorder** to move it with the left and right arrows.
Press **OK** to save the order on this TV or **Back** to cancel.
Choose **Remove from this device** and confirm to sign out that account on this TV.
Adding it again puts it last.
**Automatic login** is local to this TV. Use **Connected devices**
on the TV or the Web to revoke one account on a particular installation.

Use HTTPS on untrusted networks. HTTP is supported for trusted LAN deployments.
Each account has a separate refresh token encrypted with Android Keystore.
Access tokens stay in memory. Both TV sign-in methods grant viewer access,
including when the account belongs to an administrator.

## LAN discovery

DNS-SD advertises `_ferelix._tcp.local.` over IPv4. Set `FERELIX_MDNS_PORT` to
the reachable HTTP port to enable announcements in the API process. Set
`FERELIX_MDNS_ADDRESS` to the LAN IPv4 address on multi-interface hosts.
Leave discovery disabled for a loopback-only API or an HTTPS-only reverse proxy.

For Docker bridge deployments including Unraid, leave the API on its bridge.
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
