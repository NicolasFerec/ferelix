# Product releases

The [release list](https://github.com/NicolasFerec/ferelix/releases) contains two products sharing a version sequence since `0.1.0-alpha.15`. A release only publishes the selected product. The server embeds the web client. Android can ship separately, even from the same commit.

| Product | Git tag example | Delivery |
| --- | --- | --- |
| Ferelix Server | `server/v0.1.0-alpha.1` | `ghcr.io/nicolasferec/ferelix-server:0.1.0-alpha.1` for amd64 and arm64 |
| Ferelix Android | `android/v0.1.0-alpha.1` | Signed APK, optional [Google Play bundle](google-play.md), checksums and per-release `android.json` manifest |

Server releases and pre-releases include both native distributions by default alongside Docker. Clear **linux** or **windows** to skip that distribution. For a native-only server preview, clear **docker** and keep at least one native distribution selected. Stable releases require Docker to promote `latest`. Android ignores all three options.

- **Linux** includes [desktop installers, a headless script and native server packages](../linux/README.md) for x86-64 and ARM64 with per-architecture SHA-256 checksums. Run the **Linux server packages** workflow manually to test without publishing.
- **Windows** includes x64 and ARM64 installers, each with its own update manifest, signature and blocks.

Docker users can pin a version or follow a channel.

- `dev` follows relevant changes on main (automatic amd64 builds). Existing Unraid and Compose installations using `rolling` must switch to `dev` to keep receiving development builds.
- `latest` follows stable server releases only. GitHub's repository-wide Latest marker is also reserved for stable server releases.
- `preview` follows published server pre-releases that include Docker (alpha, beta and release candidates). Native-only releases leave it unchanged. Pull the tag and recreate the container to update, or pin an exact version such as `0.1.0-alpha.8`.

If updating `preview` fails after publication, check that no newer Docker pre-release exists. Retry with the digest from the published release notes using `docker buildx imagetools create -t ghcr.io/nicolasferec/ferelix-server:preview ghcr.io/nicolasferec/ferelix-server@sha256:DIGEST`.

Android releases continue the version sequence from the historical `android-tv/v*` tags. The app ID and release signing key are unchanged.

For Android, find the newest stable release starting with **Ferelix Android**. Verify the downloaded APK with `sha256sum -c ferelix-android-VERSION.apk.sha256`. Locally built test APKs use a different key and may need to be uninstalled first, which removes local app data.

## Publishing

1. Merge the changes and check CI. Open **Actions → Publish release → Run workflow** on **main**. Only main can publish. The workflow uses the commit selected at dispatch time.
2. Select `server` or `android`. Set **channel** explicitly. The default `preview` publishes a GitHub pre-release. Choose `stable` for a public release, including a version with an alpha suffix. This also selects the Linux package repository and Docker channel for server releases. Google Play distribution remains a separate input. Windows in-app updates still require the release flag and version suffix to agree. Leave **version** at `0.1.0-alpha` for the next alpha. To change series, enter e.g. `0.1.0-beta`, `0.1.0-rc` or the stable version `0.1.0`. An explicit preview number is accepted only if it matches the automatic choice. Moving to a newer series closes the previous one for both products.
3. Both products require [Interface checks](../design/verification.md#releases-and-pre-releases) on `preview` and `stable`. If a screenshot or emulator test fails, inspect the **ferelix-interfaces** artifact before retrying. You can also run **Actions → Interface checks** on a branch without publishing.
4. After the required checks pass, the workflow publishes the selected product and creates the prefixed tag and release. Notes cover first-parent commits touching product paths since the previous tag of that product. For a coordinated launch, dispatch once per product on the same commit, server first.

The workflow queues both products together. The first run starts at alpha.15, after Android alpha.14 and server alpha.9. The second product reuses the latest number if it targets the same commit in the same series. Otherwise each preview takes the next number, so Android can ship alpha.16 alone, the server alpha.17 alone, and both alpha.18. Each product keeps its own tag and release notes. The resolved version appears in the run summary.

The shared sequence respects Android's 30 previews per phase. After alpha.30, select the next phase or a newer base version. If another release has taken the planned number since a failed build, dispatch a fresh run to rebuild with the new number.

To add signed Linux installers to the existing joint alpha.15 release, follow [Linux promotion](../linux/repository/README.md#promote-an-existing-preview). Do not dispatch another product release for that version.

Never pre-create tags. Pushing a tag alone does not publish. Stable server releases stay in draft until Docker `latest` is promoted. If promotion fails, verify no newer stable release exists, then promote the digest recorded in the draft with `docker buildx imagetools create -t ghcr.io/nicolasferec/ferelix-server:latest ghcr.io/nicolasferec/ferelix-server@sha256:DIGEST`. Once promotion succeeds, publish the existing draft with `gh release edit server/vVERSION --draft=false --latest`. Do not reuse a published version.

## Android signing

For the optional `google_play` input, see [Play setup, testing tracks and retries](google-play.md). Keep it disabled for APK-only releases.

Before the first public release, back up a dedicated signing key securely and set these Actions secrets. Preserve the same key across versions so installed apps can upgrade.

- `ANDROID_TV_RELEASE_KEYSTORE_BASE64` · base64-encoded keystore
- `ANDROID_TV_RELEASE_STORE_PASSWORD` · keystore password
- `ANDROID_TV_RELEASE_KEY_ALIAS` · signing key alias
- `ANDROID_TV_RELEASE_KEY_PASSWORD` · signing key password

The release job signs the optimized unsigned build with apksigner. There is no debug-key fallback. Android version codes start above historical releases at 200000 plus 100 times the first-parent commit count on main. Each commit reserves its first code for [automatic internal testing](google-play.md#automatic-internal-updates) and the next 99 for manual Android releases. The release manifest `android.json` records the actual code for Play retries, including older releases. Normal debug and optimized test builds keep their development versions.

## Samsung TV

Select `tizen` in **Publish release** on main. Tizen has an independent
`tizen/v` sequence. Start with `0.1.0-alpha` on the preview channel. Each
alpha, beta and rc phase supports up to 30 builds. The numeric widget version
uses the patch times 100 plus 1–30, 31–60, 61–90 or 99 for stable.
GitHub distributes a ZIP and SHA-256 checksum. Signing happens on the
user's computer with the target TV's DUID. See the [installation guide](tizen/README.md).
