# Rust desktop experiment

This is a parallel prototype. Production packages, partial updates and interface baselines still use the existing desktop implementation.

Rust draws the catalogue on demand with egui and OpenGL. Stock libmpv owns a second window, the video surface and its on-screen controls. The app never reads video frames back or uploads full-screen UI bitmaps during playback. It asks mpv for the decoder inventory and negotiates a session with Ferelix. When mpv reports a playback error it can retry once with stream copying disabled and a new generation.

The prototype supports manual sign-in, a small bilingual catalogue, search, resume, watchlist browsing, playback from cards with a playable file, and optional audio passthrough. It loads up to 18 cards per request. It lacks series navigation, saved accounts, refresh, discovery, custom player controls, installers and updates. Use a test account. Normal playback sends real progress.

## Run

Use stable Rust and the system graphics drivers. Linux needs libmpv.so.2 with gpu-next and Wayland Vulkan support on Wayland. On Windows place a matching libmpv-2.dll beside the executable. The existing ../windows-mpv.ps1 fetches the pinned build in the current directory. Move the DLL to target/release after building.

```sh
cargo build --release --locked
cargo test --locked
target/release/ferelix-native --check-player
target/release/ferelix-native
```

The manual Test Suite compiles and tests all four platforms, enforces 20 million bytes for the executable alone, and checks HEVC decoder discovery. Always account separately for the decoder and its dependencies. The check does not exercise a physical display.

## Reproduce the Linux probe

Use an isolated Wayland session with no DISPLAY, a Vulkan GPU, a recent mpv, FFmpeg with x265 and x264, the repository Node version and installed web test dependencies. From this directory after the release build, use a fresh path for the synthetic signal.

```sh
FERELIX_TEST_4K=1 bash ../prototype/hdr10.sh target/signal.mkv
node probe.mjs target/signal.mkv
FERELIX_TEST_FALLBACK=1 node probe.mjs target/signal.mkv
FERELIX_TEST_PQ=1 node probe.mjs target/signal.mkv
FERELIX_CAPTURE=1 node probe.mjs target/signal.mkv
```

The loopback fixture supplies a synthetic account, posters, scoped URLs, heartbeats and session closure. The fallback case corrupts DirectPlay and serves real H.264 HLS segments after negotiation. Forced PQ checks a 10-bit or higher output and a BT.2020/PQ description applied to a Wayland surface. It cannot confirm panel behavior.

Results go to target/probe/{auto,fallback,pq}. The capture run overwrites auto results and adds expensive readbacks. Keep its numbers separate. Memory is median process PSS from smaps_rollup sampled every 250 ms, including mapped libraries proportionally. CPU is process time as a percentage of one core. Neither includes the test server, compositor or separate GPU memory. The short, silent synthetic test is for comparison on the same host.
