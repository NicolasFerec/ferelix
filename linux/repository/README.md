# Linux package publication

The Static application `ferelix-packages` on Clever Cloud runs the Caddyfile at its deployment root with `CC_HEALTH_CHECK_PATH=/health`. It only redirects downloads. Versioned binaries live in GitHub Releases. Signed metadata lives on the `linux-repository` branch of this repository. No Clever credential is needed in Actions.

## Desktop releases

Before the first Desktop publication, deploy this [Caddyfile](Caddyfile) and check `bash linux/repository/test.sh https://repo.ferelix.app desktop`. Both Linux package managers need the Desktop paths to redirect to GitHub release assets. The metadata branch only hosts indexes. The desktop signing job checks these redirects before publishing. The manual Test Suite also runs all redirects against an isolated Caddy container.

## Release flow

Run **Publish release** from `main` for the server with Linux enabled. First deploy the updated Caddyfile and run `linux/repository/test.sh`. The native builders run package lifecycle tests. The `linux-sign` job uses the OpenPGP signing subkey from the `LINUX_SIGNING_KEY` secret in the main-only `linux-release` environment. It signs RPMs, recomputes checksums, signs flat APT and RPM indexes and checks them with APT and DNF. Standalone package builds are unsigned.

Only after publishing the GitHub release does `linux-repository` push metadata. For a stable server release it updates stable and preview in one commit using the same signed indexes and binaries. Pre-releases update preview only. Maintenance updates the selected channel only. The first run creates the metadata branch. A failed metadata push can be retried by rerunning that job while its seven-day artifact is available. Older releases cannot replace a newer index. Cached metadata may take several minutes to refresh. Never replace published binaries in place.

## Promote an existing preview

Use **Add stable Linux installers to Latest** from `main` for a public `vVERSION` tag sharing its commit with `server/vVERSION`. For example, enter `0.1.0-alpha.15`. Leave **publish** unchecked to test the install and signed indexes. Check it to publish the stable repository, verify the live metadata and package URLs, then attach the desktop DEB, RPM, headless script and their signatures to Latest. No Android, Windows or Docker release is triggered.

The planner pins the most recent preview repository commit for that specific version. Both native runners download the original packages by hash. The stable installers register the stable update source on fresh installations. Existing preview installations stay on preview. The original standalone server packages still embed preview, so use the stable installers for this release. Maintenance checks the original package and updates only the selected repository. Promotion rejects dependency downgrades and never overwrites existing assets. Retry the publish job with the same signed artifacts after a transient repository failure.

## Component maintenance

The **Update Linux components** workflow polls upstream GitHub releases daily (03:17 UTC preview, 05:17 UTC stable) or on manual dispatch from main. Each channel starts after its first split server release. A channel with no release or no changes skips builds, signing and publication. Release and maintenance jobs share a concurrency group.

- `linux/components.json` selects the Jellyfin FFmpeg series and minimum revision. Only non-draft, non-prerelease builds with both GNU/Linux archives and GitHub SHA-256 digests qualify. Review series changes separately. The portable builds come from [Jellyfin FFmpeg](https://github.com/jellyfin/jellyfin-ffmpeg). Check redistribution terms, including FDK AAC, and access to corresponding sources before public distribution.
- Runtime updates follow the released Python minor series via Astral python-build-standalone. The uv resolver uses the released server constraints and locked dependency versions as floors. Three-part versions can receive patch updates. The resolution cutoff is the later of three days ago and the newest artifact in the released lockfile. Only hashed wheels are installed. The packaged interpreter must provide SQLite 3.55 or newer.
- Each changed component receives a monotonically increasing timestamp revision. APT and DNF compare these revisions. The upstream versions, input digests and signed package hashes are in the channel manifest. The server requires at least the revisions tested on its release. Maintenance downloads the exact published server and previous dependencies by hash for upgrade tests. Unchanged packages retain their original bytes and signature. Native runners fetch them by digest for lifecycle testing and cache them by architecture and revision. Only changed binaries pass between jobs. The signing job combines the existing metadata fragments in `parts/<channel>/<architecture>/` with the newly signed package metadata and verifies all three indexed versions.
- New component assets live at `linux/v<revision>` in a separate GitHub prerelease, never marked latest. A maintenance publication only uploads changed components, their manifest and the runtime requirements when applicable. It updates the signed indexes without creating a server tag. A stale manifest cannot overwrite a newer publication.
- The signing key is only available to the isolated signing job. The universal desktop installers, headless script and their detached signatures ship only with server releases. The RPM installer is also signed internally. These first-install assets stay out of the three-package indexes and component-only jobs. Host administrators retain control over unattended upgrades.

## Routing

A versioned URL such as `https://repo.ferelix.app/packages/ferelix-server-0.1.0-alpha.2-x86_64.deb` redirects to the matching release asset. Caddy also handles the package paths relative to each index. The version pattern covers alpha, beta, rc and stable releases without a new Clever deployment.

Only routing changes need a Clever deployment. Deploy the Caddyfile at the root of the Clever deployment branch. Do not deploy the monorepo or include local CLI credentials. Run `linux/repository/test.sh` to check the public hostname. Pass the application's HTTPS test origin without a trailing slash to test it directly.
