# Product releases

Stable subscribers receive stable releases. Preview subscribers receive both stable releases and pre-releases. You can publish a stable release directly.

Merging to main does not publish an application or Docker image. Run **Actions → Publish release** once for all changed products. Each keeps its own tag and [GitHub release](https://github.com/NicolasFerec/ferelix/releases).

| Product | Git tag example | Delivery |
| --- | --- | --- |
| Ferelix Server | `server/v0.1.0-alpha.1` | `ghcr.io/nicolasferec/ferelix-server:0.1.0-alpha.1` for amd64 and arm64 |
| Ferelix Android | `android/v0.1.0-alpha.1` | Signed APK, optional [Google Play bundle](google-play.md), checksums and per-release `android.json` manifest |
| [Ferelix Desktop](../clients/desktop/README.md) | `desktop/v0.1.0-alpha.1` | Windows EXE and Linux DEB/RPM on x64 and ARM64, with component updates |
| Ferelix Tizen | `tizen/v0.1.0-alpha.1` | ZIP for local signing and installation |

Server releases and pre-releases include both native distributions by default alongside Docker. Clear **linux** or **windows** to skip that distribution. For a native-only server preview, clear **docker** and keep at least one native distribution selected. Stable releases require Docker to promote `latest`. Android ignores all three options.

- **Linux** includes [desktop installers, a headless script and native server packages](../linux/README.md) for x86-64 and ARM64 with per-architecture SHA-256 checksums. Run the **Linux server packages** workflow manually to test without publishing.
- **Windows** includes x64 and ARM64 installers, each with its own update manifest, signature and blocks. The [Windows updater](../windows/README.md) keeps the preview subscription when it installs a stable build.

Docker users can pin a version or follow a channel.

- The old `dev` and `rolling` tags no longer receive builds. Existing Unraid and Compose installations must explicitly change their image. Choose a version at least as recent as the installed build to avoid a database downgrade. New templates use `preview` until the first stable image is available.
- `latest` follows stable server releases only. GitHub's repository-wide Latest marker is also reserved for stable server releases.
- `preview` follows stable releases and server pre-releases that include Docker (alpha, beta and release candidates). Native-only releases leave it unchanged. Pull the tag and recreate the container to update, or pin an exact version such as `0.1.0-alpha.8`.

If updating `preview` fails after publication, check that no newer Docker pre-release exists. Retry with the digest from the published release notes using `docker buildx imagetools create -t ghcr.io/nicolasferec/ferelix-server:preview ghcr.io/nicolasferec/ferelix-server@sha256:DIGEST`.

Android releases continue the version sequence from the historical `android-tv/v*` tags. The app ID and release signing key are unchanged.

For Android, find the newest stable release starting with **Ferelix Android**. Verify the downloaded APK with `sha256sum -c ferelix-android-VERSION.apk.sha256`. Locally built test APKs use a different key and may need to be uninstalled first, which removes local app data.

## Publishing

1. Select **main** and leave **product** on **changed**. The workflow compares the selected commit with each product’s last non-draft publication. Stable compares against the last stable only. Preview compares against the newest stable or preview. A first publication includes the product. If nothing changed, the workflow stops before building. The historical joint public alpha.15 is the initial stable baseline for server and Android.
2. Keep **preview** to publish pre-releases or choose **stable** for public releases. With **google_play** set to **auto**, Android releases and pre-releases go to the Google Play closed test (`alpha`) until production access is available. Both also publish the APK and bundle to GitHub.
3. Leave **version** empty. Server, Android, Desktop and Tizen each advance their own version. Release notes link to the commit and workflow run shared by products published together. Unchanged products keep their version. Previews progress through alpha, beta and RC (30 each). Stable drops the suffix. After a stable release the next cycle starts at the next patch. To change series, specify a preview series such as `0.2.0-beta` or a stable version such as `0.2.0`.
4. Run the workflow. The summary lists the selected products and versions. Each product builds and publishes independently. Releases and previews keep package checks, release lint and signature verification. They rely on PR tests and do not wait for [nightly or manual interface checks](../design/verification.md#nightly-and-manual-interface-checks).

Desktop always builds Windows and Linux for both architectures. The server distribution switches do not limit Desktop. Server and Desktop publish Linux indexes sequentially to preserve both products on the shared repository branch.

Web changes affect the server, Desktop and Tizen. Markdown and test directories are excluded. To force a single build, select **server**, **android**, **desktop** or **tizen**. For a failed upload after GitHub publication, retry the relevant distribution step instead of publishing a new version. See [Google Play retries](google-play.md#subsequent-builds).

To add signed Linux installers to the existing joint alpha.15 release, follow [Linux promotion](../linux/repository/README.md#promote-an-existing-preview). Do not dispatch another product release for that version.

Never pre-create tags. Pushing a tag alone does not publish. Stable server releases stay in draft until Docker `latest` is promoted. If promotion fails, verify no newer stable release exists, then promote the digest recorded in the draft with `docker buildx imagetools create -t ghcr.io/nicolasferec/ferelix-server:latest -t ghcr.io/nicolasferec/ferelix-server:preview ghcr.io/nicolasferec/ferelix-server@sha256:DIGEST`. Once promotion succeeds, publish the existing draft with `gh release edit server/vVERSION --draft=false --latest`. Do not reuse a published version.

## Android signing

For the optional `google_play` input, see [Play setup, testing tracks and retries](google-play.md). Keep it disabled for APK-only releases.

Before the first public release, back up a dedicated signing key securely and set these Actions secrets. Preserve the same key across versions so installed apps can upgrade.

- `ANDROID_TV_RELEASE_KEYSTORE_BASE64` · base64-encoded keystore
- `ANDROID_TV_RELEASE_STORE_PASSWORD` · keystore password
- `ANDROID_TV_RELEASE_KEY_ALIAS` · signing key alias
- `ANDROID_TV_RELEASE_KEY_PASSWORD` · signing key password

The release job signs the optimized unsigned build with apksigner. There is no debug-key fallback. The numeric version code reserves 100 slots per patch, with 30 slots each for alpha, beta and rc (1–30), followed by stable. Minor and patch must be below 1000 and the code must fit Android's 2,100,000,000 limit. Normal debug and optimized test builds keep their development versions.

## Samsung TV

Tizen versions start at `tizen/v0.1.0-alpha.1`. Each
alpha, beta and rc phase supports up to 30 builds. The numeric widget version
uses the patch times 100 plus 1–30, 31–60, 61–90 or 99 for stable.
GitHub distributes a ZIP and SHA-256 checksum. Signing happens on the
user's computer with the target TV's DUID. See the [installation guide](tizen/README.md).
