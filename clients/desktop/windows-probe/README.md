# Windows playback comparison

This offline Tauri experiment mounts the real Vue server connection page with discovery disabled. It starts measurements after the form mounts. It does not expose a media command to the page, reuse real accounts, modify user libraries or replace the packaged client.

## Run

Dispatch Test Suite on this branch. Download the windows-signals artifact and both playback reports. Each architecture consumes byte-identical synthetic clips. The native OS and installed codecs can differ between runners.

For a local run, use a Windows desktop with WebView2, stable Rust MSVC and the web dependencies installed. Extract the shared signals directly to the signals directory beside this file. Alternatively, generate them on Linux with FFmpeg by running `bash signals.sh signals` here and copy the directory. All audio tracks are silent. Run these PowerShell commands from this directory after selecting the repository Node version.

```powershell
Push-Location ..
node build.mjs
Pop-Location
cargo +stable build --release --locked --bins
../windows-mpv.ps1
Move-Item -Force libmpv-2.dll target/release/
./measure.ps1
python report.py reports
```

On any host, run `python report.py path/to/extracted/report` for one Windows machine. Run `python -B -m unittest` for report tests. Only use synthetic test files. The probe reads local paths and exercises the decoders without the server's streaming decisions.

## Interpret the results

- The independent Media Foundation Source Reader test requests nonempty uncompressed samples separately for video and audio. Each track runs in a separate worker with a five-second timeout. A timeout is inconclusive. A failed request can reflect the available output formats, container support or installed codecs. It cannot prove a codec is universally unsupported.
- Windows MediaPlayer uses frame server mode. Success requires at least 12 frame events and progress. This is a muted decoder test. A video can play even if Windows discarded the audio track. Check both Source Reader columns as well.
- The other two runs use the same Rust libmpv wrapper as the native experiment. One requests gpu-next with D3D11 and allows a software adapter. The other disables hardware decoding and presentation. Both require progress, video dimensions and an audio sample rate. Inspect hwdec-current and dropped frames before drawing performance conclusions.
- Playback checks cover 7 seconds for 1080p H.264 and 4K HEVC HDR10, 1.5 seconds for other samples. Check elapsed time for stalls. A successful job means the experiments ran, including negative codec results.
- The CSV sums private committed bytes and CPU for Tauri and descendant WebView2 processes. Private commit differs from resident RAM, Linux PSS and VRAM. The report skips startup and CPU intervals with process turnover. External system services are excluded. The short synthetic runs are diagnostic. Do not rank presentation costs across a frame server, a rendered window and a null output.
- Physical HDR, display switching, A/V sync, passthrough, subtitles, Vue controls above native video and end-to-end Ferelix DirectPlay remain separate checks.
