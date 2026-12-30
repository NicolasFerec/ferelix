# Client audit

Baseline **1072ce3**. The [matrix](coverage.md) inventories the Web views and Android reader flows, including screens presented as dialogs. The Web routes live in [the router](../clients/web/src/router/index.ts). The Android graph is in [MainActivity](../clients/android/app/src/main/java/app/ferelix/MainActivity.kt) and [Accounts](../clients/android/app/src/main/java/app/ferelix/Accounts.kt). Phone and TV share a Compose implementation with separate input and layout paths. Tablet uses the adaptive touch path.

## Findings and follow-up

| Observation | Decision for this baseline |
| --- | --- |
| Web file cards calculated a fraction locally. File details showed 100% for any watched item. Android posters looked for the item fraction even on file cards. | Server now projects the percentage for both. Use the watched badge independently. Keep a legacy fallback for older responses. |
| Web repeated its near-end rule even when the server explicitly offered resume. Android relied on the active flag. | Honor the explicit flag across file details and playback. Preserve the old heuristic only for responses without that flag. |
| The Watchlist row was missing on Android. Android inserted recent titles when Home was empty. | Every client shows Continue watching, Watchlist and configured rows, skipping empty rows. No fallback. |
| New arrivals were only signalled on Web. | Display the account badge and acknowledge an opened followed title from either Watchlist surface. |
| Android and paired Web users could not edit all playback defaults. | Use the scoped playback settings API. Keep rendering and device capabilities local. |
| Web offered extra actions after an episode. | For a ready target keep only Play now and Back. Honor autoplay. |
| The admin inbox was initially counted as a reader gap. | The inbox, metadata editing, setup and server administration are Web-only. Readers report issues and consult their own reports everywhere. |
| Input and screen size differ across clients. | Preserve shared content, hierarchy and outcomes with native input, preview, focus and layout. |
| Web types come from OpenAPI. Android reads JSON dynamically for cache, media and device-specific fields. | Keep the current adapters. Share wire examples and test selected projections. A full Kotlin binding migration would need version-tolerant DTOs and separate cache compatibility checks. |

## Evidence limits

A source or test link identifies where to verify a feature. It does not certify every action. The fixture gallery covers English home, search, movie, direct series, playback preferences and next-episode states for four profiles. Unit suites check both translation catalogues. Physical remotes, tablets, accessibility services, live accounts, full media delivery and external integrations are separate test environments. Record uncovered paths in the PR and extend the scenarios when fixing a divergence.
