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

A source or test link identifies where to verify a feature. It does not certify every action. The fixture gallery covers English sign-in, home, search, movie, direct series, playback preferences, active player controls and next-episode states for seven profiles. Windows and Linux use their own WebViews for every capture. The logo is exercised on all installed clients and Web TV. Unit suites check both translation catalogues. Physical remotes, tablets, accessibility services, live accounts, full media delivery and external integrations are separate test environments. Record uncovered paths in the PR and extend the scenarios when fixing a divergence.

## Web TV and Samsung

The Web TV profile covers the browser entry at `/?mode=tv` and the Tizen package. The [Web entry point](../clients/web/src/main.ts) mounts one Vue root with the [same router](../clients/web/src/router/index.ts) and translation catalogue for desktop, touch and TV. TV uses in-memory history to preserve focus without navigating away from the widget file. The [Tizen entry point](../clients/tizen/src/main.ts) installs the Samsung runtime before loading the Web entry point. Browser sessions use the Web account and HTML video. Samsung keeps its server picker and paired viewer session and shares the same HTML media element and HLS.js engine. The Web dashboard stays outside TV mode.

The [home rows](../clients/web/src/composables/useHomeRows.ts), [catalogue pages](../clients/web/src/services/cataloguePages.ts), [watchlist changes](../clients/web/src/services/watchlist.ts), [preload](../clients/web/src/composables/usePlaybackPreload.ts), [session ownership and negotiation](../clients/web/src/composables/usePlaybackSession.ts) and [segment decisions](../clients/web/src/services/segments.ts) are shared with the desktop and touch views. TV presents paged rails, focus and overlays. Its player drives the selected decoder through a stream URL, while the desktop player can adopt an already buffered video element.

The [shared TV UI](../clients/web/src/tv/) uses the server catalogue, watch history, profile, community and playback contracts. The library toolbar opens configured rows, facets, advanced rules, sorting and the alphabet. Search lists local titles before people and outside-library matches. Watchlist separates available and pending titles. Long OK opens selection actions. Bulk changes use the server preview and revision token. Device subtitle size, delay and burn-in stay local.

The [interaction suite](../clients/web/tests/visual/tizen.mjs) exercises Web TV and a compiled Samsung package with a real silent video fixture. The Android TV reference is a visual and behavioral guide. Each profile has its own rendering baseline. A green report does not verify physical playback, frame-rate switching, LAN discovery, or the real Samsung keyboard. Android and compatible Samsung TVs discover local servers via UDP broadcast and DNS-SD. The widget test simulates a public HTTPS response and a Ferelix zeroconf response and checks retry, selection and fallback without sockets. Manual entry defaults to HTTPS on Samsung.
