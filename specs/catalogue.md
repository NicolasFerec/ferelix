# Home, library and discovery

## Continue watching

Render active items in server order. Append only next-up episodes without an active item for their series. Preserve multiple active episodes if returned. Do not infer identity from title, sort by localized labels or append next-up movies. A next episode without active progress is labelled Up next. The [examples](../contracts/scenarios/continue.json) exercise the merge before presentation filtering.

On every client, render Continue watching, Watchlist, then configured rows in server order. Hide each empty shelf. Show the empty state when all are empty, even if the library contains recent additions. Preserve the Web admin setup actions. Never invent a recent shelf or restore one from old caches. Avoid duplicating the lead row as a hero. Cached shelves are scoped to the current session. Refresh without losing the selected poster. A permission change, failed refresh or logout must never cross accounts. Report partial load, no results and retryable failure distinctly.

## Cards and grids

Use lightweight card projections. Keep the same order, user state and identity when switching between grid, row, detail and playback. File and editorial IDs can collide. Preserve library and filter context when opening or returning from a card. Page large catalogues in bounded batches. Preserve the seed during a shuffled browse. A missing image must reserve the same dimensions.

See [poster anatomy](../design/components/poster.md) and [watch state](details.md).

## Search and saved titles

Trim the query. Reset pagination and cancel or discard superseded responses. Local results precede remote people and titles even if discovery finishes first. Load more without duplicate IDs. Separate discovery outages from an empty local search. Preserve the query and position on Back. Verify empty, accented and long titles.

Watchlist membership for files and follows for external titles have distinct identifiers. Preserve available and unavailable groups, sort and pagination. If removal empties a page, return to a valid page. Home shows up to 12 available follows first and then up to 12 saved files. The Watchlist heading leads to the full page. Check both surfaces after mutation.

Display the account's unseen arrival count in navigation when positive. Opening a new arrival from either Watchlist surface sends a receipt using its provider kind and TMDB ID. The destination uses the local ID. Focus, preview, a failed request and merely visiting the list must not dismiss a notification. Refresh the count after confirmation and on foreground return. Recheck once a minute while browsing so another device can clear the badge without a catalogue change.
