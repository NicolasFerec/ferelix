# Product releases

See the [public launch checklist](launch.md) for distribution accounts, signing, stores and repositories.

The [release list](https://github.com/NicolasFerec/ferelix-server/releases) contains two independently versioned products. A release only builds the selected product. The server embeds the web client. Android TV can ship separately, even from the same commit.

| Product | Git tag example | Delivery |
| --- | --- | --- |
| Ferelix Server | `server/v0.1.0-alpha.1` | `ghcr.io/nicolasferec/ferelix-server:0.1.0-alpha.1` for amd64 and arm64 |
| Ferelix Android TV | `android-tv/v0.1.0-alpha.1` | Signed APK, checksum and per-release `android-tv.json` manifest |

Select **linux** for a server release to include the [native Linux packages](../linux/README.md) and their SHA-256 checksums. The **Linux server packages** workflow also supports manual testing without publishing a release. It also runs for native rolling builds.

## Native server rolling

Relevant pushes to main build Windows and Linux in parallel. Each new build supersedes unfinished builds for its platform. The [server rolling prerelease](https://github.com/NicolasFerec/ferelix-server/releases/tag/server/rolling) updates only after both package checks succeed. Publication is serialized and runs to completion. The tag is a persistent download location. See the release notes for the exact revision.

- Windows uses the signed update manifest. Keep the same RSA key for rolling and versioned releases.
- Linux offers DEB and RPM packages with fixed filenames and SHA-256 checksums. Install updates manually until package repositories exist.
- The version is `0.0.0-rolling.N` where N counts first-parent commits on main. Keep main history append-only. A later numbered release sorts above this series in APT and DNF. Avoid downgrading an existing installation.
- Android TV keeps its test APKs in Actions. This workflow does not publish an Android release.

## Docker channels

Docker users can pin a version or follow a channel.

- `rolling` follows relevant changes on main (automatic amd64 builds). Existing Unraid and Compose settings stay unchanged.
- `preview` follows the most recent server alpha, beta or release candidate.
- `latest` follows stable server releases only. GitHub's repository-wide Latest marker is also reserved for stable server releases.

The preview and stable channels start with their first respective publication. For Android, find the newest release starting with **Ferelix Android TV** in the desired channel. Verify the downloaded APK with `sha256sum -c ferelix-android-tv-VERSION.apk.sha256`. Test APKs from Actions use a different key and may need to be uninstalled first, which removes local app data.

## Publishing

1. Merge the changes and check CI. Open **Actions → Publish release → Run workflow** on **main**. Only main can publish. The workflow uses the commit selected at dispatch time.
2. Select `server` or `android-tv` and enter a version without a leading v. Use e.g. `0.1.0-alpha.1`, `0.1.0-beta.1`, `0.1.0-rc.1`, then `0.1.0`. Versions must increase within each product, including previews. Finish a stable release before starting previews of the next minor version if you need that stable release.
3. The workflow runs product checks, builds the artifact and creates the prefixed tag and release. Notes cover first-parent commits touching product paths since the previous tag of that product. For a coordinated launch, run once per product. Publish the compatible server first.

Never pre-create tags. Pushing a tag alone does not publish. If Docker channel promotion fails after GitHub publication, verify the release is still current, then promote the recorded digest with `docker buildx imagetools create -t ghcr.io/nicolasferec/ferelix-server:CHANNEL ghcr.io/nicolasferec/ferelix-server@sha256:DIGEST`. Do not reuse a published version.

## Android signing

Before the first public release, back up a dedicated signing key securely and set these Actions secrets. Preserve the same key across versions so installed apps can upgrade.

- `ANDROID_TV_RELEASE_KEYSTORE_BASE64` — base64-encoded keystore
- `ANDROID_TV_RELEASE_STORE_PASSWORD` — keystore password
- `ANDROID_TV_RELEASE_KEY_ALIAS` — signing key alias
- `ANDROID_TV_RELEASE_KEY_PASSWORD` — signing key password

The release job signs the optimized unsigned build with apksigner. There is no debug-key fallback. The numeric version code reserves 100 slots per patch, with 30 slots each for alpha, beta and rc (1–30), followed by stable. Minor and patch must be below 1000 and the code must fit Android's 2,100,000,000 limit. Normal debug and optimized test builds keep their development versions.
