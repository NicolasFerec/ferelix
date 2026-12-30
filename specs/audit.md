# Client audit

Baseline **1072ce3**. The [matrix](coverage.md) inventories the Web views and Android reader flows, including screens presented as dialogs. The Web routes live in [the router](../clients/web/src/router/index.ts). The Android graph is in [MainActivity](../clients/android/app/src/main/java/app/ferelix/MainActivity.kt) and [Accounts](../clients/android/app/src/main/java/app/ferelix/Accounts.kt). Phone and TV share a Compose implementation with separate input and layout paths. Tablet uses the adaptive touch path.

## Findings and follow-up

| Observation | Decision for this baseline |
| --- | --- |
| Web file cards calculated a fraction locally. File details showed 100% for any watched item. Android posters looked for the item fraction even on file cards. | Server now projects the percentage for both. Use the watched badge independently. Keep a legacy fallback for older responses. |
| Web repeated its near-end rule even when the server explicitly offered resume. Android relied on the active flag. | Honor the explicit flag across file details and playback. Preserve the old heuristic only for responses without that flag. |
| Web and Android both merge resume and next-up. Web has a saved shelf and Android filters remote episodes and supplies a recent fallback. | Share merge examples. Keep shelf differences visible as an open product decision. |
| Web provides admin setup, identification, artwork, locks, library settings, tasks, diagnostics, streaming controls, GPU, integrations, updates and logs. Android is a reader. | Track Web administration as a separate scope. No admin expansion in this change. |
| Android links out for account configuration. The Web inbox has no full Android counterpart identified. | Track both as partial pending a decision on the desired reader scope. |
| Web offers hover and separate playback targets. Android uses long press, touch scroll and TV focus preview. | Retain accessible native controls. Check the same content and resulting action on each. |
| Web types come from OpenAPI. Android reads JSON dynamically for cache, media and device-specific fields. | Keep the current adapters. Share wire examples and test selected projections. A full Kotlin binding migration would need version-tolerant DTOs and separate cache compatibility checks. |

## Evidence limits

A source or test link identifies where to verify a feature. It does not certify every action. The fixture gallery covers English home, search, movie, direct series and next-episode states for four profiles. Unit suites check both translation catalogues. Physical remotes, tablets, accessibility services, live accounts, full media delivery and external integrations are separate test environments. Record uncovered paths in the PR and extend the scenarios when fixing a divergence.
