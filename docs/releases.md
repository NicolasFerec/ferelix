# Product releases

The [release list](https://github.com/NicolasFerec/ferelix/releases) contains two independently versioned products. A release only builds the selected product. The server embeds the web client. Android can ship separately, even from the same commit.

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
2. Select `server` or `android` and enter a version without a leading v. Use e.g. `0.1.0-alpha.1`, `0.1.0-beta.1`, `0.1.0-rc.1`, then `0.1.0`. Versions must increase within each product, including previews. Finish a stable release before starting previews of the next minor version if you need that stable release.
3. The workflow runs product checks, builds the artifact and creates the prefixed tag and release. Notes cover first-parent commits touching product paths since the previous tag of that product. For a coordinated launch, run once per product. Publish the compatible server first.

Never pre-create tags. Pushing a tag alone does not publish. Stable server releases stay in draft until Docker `latest` is promoted. If promotion fails, verify no newer stable release exists, then promote the digest recorded in the draft with `docker buildx imagetools create -t ghcr.io/nicolasferec/ferelix-server:latest ghcr.io/nicolasferec/ferelix-server@sha256:DIGEST`. Once promotion succeeds, publish the existing draft with `gh release edit server/vVERSION --draft=false --latest`. Do not reuse a published version.

## Android signing

For the optional `google_play` input, see [Play setup, testing tracks and retries](google-play.md). Keep it disabled for APK-only releases.

Before the first public release, back up a dedicated signing key securely and set these Actions secrets. Preserve the same key across versions so installed apps can upgrade.

- `ANDROID_TV_RELEASE_KEYSTORE_BASE64` · base64-encoded keystore
- `ANDROID_TV_RELEASE_STORE_PASSWORD` · keystore password
- `ANDROID_TV_RELEASE_KEY_ALIAS` · signing key alias
- `ANDROID_TV_RELEASE_KEY_PASSWORD` · signing key password

The release job signs the optimized unsigned build with apksigner. There is no debug-key fallback. The numeric version code reserves 100 slots per patch, with 30 slots each for alpha, beta and rc (1–30), followed by stable. Minor and patch must be below 1000 and the code must fit Android's 2,100,000,000 limit. Normal debug and optimized test builds keep their development versions.
