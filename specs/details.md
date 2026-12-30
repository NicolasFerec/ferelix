# Details and viewing state

## Authority

The server owns watched thresholds, revisions, availability, resume eligibility, remaining seconds and segment boundaries. See [metadata and viewing](../docs/metadata-and-viewing.md), [the projection](../server/app/services/card_progress.py) and [examples](../contracts/scenarios/viewing.json).

| Input | Presentation |
| --- | --- |
| New or reset | Play, no bar |
| Active resume | Resume at the absolute position, bar only for positive progress |
| Watched without resume | Watched badge, Play, no bar |
| Watched plus active | Badge and actual rewatch progress, Resume |
| Active with unknown duration | Resume, no invented percentage or time left |
| Next episode | Up next, no previous episode's bar |

For an item use top-level `resume_active`. For a physical file read `user_view.resume_active`. Prefer the server's `progress_percent` on both. Only old file responses may need position divided by duration. Clamp the fraction. Round remaining minutes up, preferring `remaining_seconds`. For a shared file, an episode occupies [start, end). Its percentage is relative to that interval and its seek position stays absolute. An ambiguous multiple link has no active item resume.

Preserve watched and active independently. Use the supplied revision for a manual change. On conflict reload before a new decision. Preview bulk changes and show the affected scope before confirming. Revalidate related shelves, details and selection after success.

## Routing

- Movie and episode details identify the editorial item, playable file, tracks and return context. When unavailable, present the reason and permitted non-play actions. Missing artwork or provider data should not hide local playback.
- Series, season and collection actions resolve continuation on the server. Respect ready, missing, upcoming and unavailable results. Opening a different season only changes the browser section. Cover direct, mixed and season layouts, including specials and pagination.
- Remote works and people have provider identities. Preserve the path back to search or credits. Avoid issuing a local mutation for an unrelated numeric ID. Admin metadata changes preserve locked fields and refresh only the intended scope.
