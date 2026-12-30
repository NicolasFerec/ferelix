# Playback contract

1. Use the chosen file and absolute position. Restored playback and an explicit seek, including zero, take precedence over automatic resume. A preload must match the final choice and be closed when abandoned.
2. Respect server-selected absolute audio and subtitle indexes. The first automatic negotiation may omit selections. Once resolved, preserve them across retries, quality changes and seeks. Explicit subtitle off is -1. Android's internal -2 means unresolved. Never send it as a selected track. See [shared cases](../contracts/scenarios/tracks.json) and [playback preferences](../docs/playback-preferences.md).
3. Advertise actual capabilities. Honor the negotiated DirectPlay, remux, audio-only or full transcode method. Wait for playable HLS data before switching. Preserve the scoped session credential, current generation and encoder ownership. Ignore stale requests. Update position and heartbeat while playing, close on exit and clean up on failure.
4. Keep retry, seek, track change and exit reachable from touch, keyboard and remote. Preserve pause and absolute time on restart. Check text and burned subtitles and a missing track.
5. Apply skip preferences per kind. Keep manual and automatic skip, undo and replay after seeking distinct. See [segments](../docs/media-segments.md).
6. End on the current title or show the resolved next episode. When autoplay is disabled, do not start a countdown. With autoplay enabled, start a ten-second countdown only for a ready target. Offer exactly **Play now** and **Back**. Play now opens the selected target once. Back cancels the timer and exits to the originating screen. No season link or separate dismiss action. A missing target must never start playback. Allow retry on lookup failure.

The gallery exercises the next-episode screen. Decoder capability, HLS recovery, seek, audio output, HDR, synchronization and device-specific performance require separate playback tests.
