# Linux package publication

The Static application `ferelix-packages` on Clever Cloud runs the Caddyfile at its deployment root with `CC_HEALTH_CHECK_PATH=/health`. It only redirects downloads. Versioned binaries live in GitHub Releases. Signed metadata lives on the `linux-repository` branch of this repository. No Clever credential is needed in Actions.

## Release flow

Run **Publish release** from `main` for the server with Linux enabled. The native builders run package lifecycle tests. The `linux-sign` job uses the OpenPGP signing subkey from the `LINUX_SIGNING_KEY` secret in the main-only `linux-release` environment. It signs RPMs, recomputes checksums, signs flat APT and RPM indexes and checks them with APT and DNF. Standalone package builds are unsigned.

Only after publishing the GitHub release does `linux-repository` push metadata for the selected channel. The first run creates the metadata branch. A failed metadata push can be retried by rerunning that job while its seven-day artifact is available. Older releases cannot replace a newer index. Cached metadata may take several minutes to refresh. Never replace published binaries in place.

## Routing

A versioned URL such as `https://repo.ferelix.app/packages/ferelix-server-0.1.0-alpha.2-x86_64.deb` redirects to the matching release asset. Caddy also handles the package paths relative to each index. The version pattern covers alpha, beta, rc and stable releases without a new Clever deployment.

Only routing changes need a Clever deployment. Deploy the Caddyfile at the root of the Clever deployment branch. Do not deploy the monorepo or include local CLI credentials. Run `linux/repository/test.sh` to check the public hostname. Pass the application's HTTPS test origin without a trailing slash to test it directly.
