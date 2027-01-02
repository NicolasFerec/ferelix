# Playback contract

1. Use the chosen file and absolute position. Restored playback and an explicit seek, including zero, take precedence over automatic resume. A preload must match the final choice and be closed when abandoned.
2. Respect server-selected absolute audio and subtitle indexes. The first automatic negotiation may omit selections. Once resolved, preserve them across retries, quality changes and seeks. Explicit subtitle off is -1. Android's internal -2 means unresolved. Never send it as a selected track. See [shared cases](../contracts/scenarios/tracks.json) and [playback preferences](../docs/playback-preferences.md).
3. Advertise actual capabilities. Honor the negotiated DirectPlay, remux, audio-only or full transcode method. Wait for playable HLS data before switching. Preserve the scoped session credential, current generation and encoder ownership. Ignore stale requests. Update position and heartbeat while playing, close on exit and clean up on failure.
4. Keep retry, seek, track change and exit reachable from touch, keyboard and remote. Preserve pause and absolute time on restart. Check text and burned subtitles and a missing track.
5. Apply skip preferences per kind. Keep manual and automatic skip, undo and replay after seeking distinct. See [segments](../docs/media-segments.md).
6. End on the current title or show the resolved next episode. When autoplay is disabled, do not start a countdown. With autoplay enabled, start a ten-second countdown only for a ready target. Offer exactly **Play now** and **Back**. Play now opens the selected target once. Back cancels the timer and exits to the originating screen. No season link or separate dismiss action. A missing target must never start playback. Allow retry on lookup failure.

The gallery checks active controls separately from the next-episode screen. On TV, use a top heading, a timeline above the transport row and visible remote focus. Up moves to the timeline, Left and Right seek, and Down returns to playback controls. Show played and buffered time when available. Use the buffered range containing the playback position, including the session offset. Decoder capability, HLS recovery, seek, audio output, HDR, synchronization and device-specific performance require separate playback tests.

### Samsung decoder negotiation

Probe the selected source on the device before playback and preloading. Use the same bounded MediaCapabilities check as Web, with the source dimensions, frame rate, bitrate, transfer function and audio format. Query the panel for UHD and HDR. Use canPlayType if the precise query is unavailable. Validate the real stream URL through HTML media events and clock progression. Packaged file URLs can fail independently of network playback. Do not select codecs by model name.

Negotiate video and audio independently. AV1 DV 10.1 with an HDR10 base can play directly in Matroska with a supported default Opus track. Both TV profiles share the HTML video element and HLS.js for MediaSource. Disable workers in the packaged app to respect the widget CSP. Use native HTML HLS when MediaSource is unavailable. Keep H.264/AAC as the recovery output. Test with the same film before and after a resume, verify the dashboard method and clock progression, and check that deliberate pause survives delayed buffering events.
7. In the active player, show regional flags before identifiable audio and subtitle tracks in both the current selection and the menus. Omit the flag for disabled subtitles and unknown regions. Label the unconstrained quality choice Original, keep explicit sizes selectable and distinguish compatibility downscaling from the original dimensions. Keep Back and hardware Stop working without a Stop button in the transport bar. Exercise the [same playback plan](../contracts/fixtures/player.json) on each layout with [the shared tracks](../contracts/fixtures/tracks.json).

## Windows and Linux

[Desktop](../clients/desktop/README.md) uses the [native bridge](../clients/web/src/services/desktop.ts) for DirectPlay and keeps HLS on the browser capability profile. Advertise the decoder inventory from the installed libmpv, including software decoders. Select tracks by absolute FFmpeg stream index. An embedded subtitle should not cause a burn-in when the native player supports it. Keep audio passthrough local and opt-in. Let the output device determine HDR signalling and apply local tone mapping for SDR. A native decoder failure returns to the existing session recovery flow with the previous position.

For DirectPlay, the desktop bridge exposes the duration of the contiguous libmpv cache ahead of the playback clock. Reset the range on seek and restore browser ranges when switching to HLS.

The [fixture test](../clients/desktop/tests/direct.mjs) exercises the Vue player and libmpv together. Run actual HDR, audio receiver and GPU tests on appropriate hardware.
