# Wayland playback experiment

The question is whether Electron can keep the shared Vue controls over a native HDR video surface with stock libmpv. This is a source-only playback test. The EXE, DEB and RPM omit the prototype modules. The normal Linux launch still uses X11.

## Reproduce

From clients/desktop, follow the [development setup](../README.md#run-locally). Use a Linux Wayland session with Vulkan, FFmpeg with libx265 and a recent libmpv. The test uses a temporary account, a loopback API, a synthetic HEVC Main 10 file and a null audio device. The mock supplies DirectPlay. Do not pass personal media.

```sh
node build.mjs --fixtures
export FERELIX_TEST_MEDIA="$PWD/dist/test-hdr10.mkv"
mkdir -p dist
bash prototype/hdr10.sh "$FERELIX_TEST_MEDIA"
env -u DISPLAY node capture.mjs --wayland-probe
```

The ordinary probe uses mpv's automatic output selection. Check the target transfer and primaries in `.visual/wayland/auto.json` at the repository root. To exercise PQ signaling independently of physical display capabilities, run the two probes in an isolated virtual KWin session instead of the last command above. This requires KWin, dbus-run-session and wayland-info.

```sh
bash prototype/virtual.sh
```

For 4K, set `export FERELIX_TEST_4K=1` before generating a new fixture and running the virtual probes. The video, Electron bitmap and mpv window will all use 3840 × 2160. Drop counters are sampled at the first screenshot, about 1.65 seconds into the video. The report’s `dropped` field counts coalesced Electron paints, separate from mpv video drops.

The second run explicitly requests a 1000 nit PQ target. It requires the compositor and Vulkan stack to support the Wayland color management protocol. It checks mpv's output and follows the BT.2020/PQ image description from creation through assignment to a surface. The two PNGs test composition. A screenshot cannot validate a physical display's HDR mode or luminance.

## Design and observations

* As in [Jellyfin's Wayland implementation](https://github.com/jellyfin/jellyfin-desktop/blob/cc9e94615fc04cce5590492f06ef5fe71d79230e/src/platform/wayland.cpp), mpv owns the window. Here mpv also composites the controls with its public [overlay-add command](https://mpv.io/manual/stable/#command-interface-overlay-add). Electron never needs mpv's Wayland pointers or the decoded frames.
* Electron renders Vue offscreen. Each paint produces a premultiplied BGRA bitmap. Only changed bands are written to an anonymous tmpfs file. The worker inherits fd 3 and acknowledges reads before the next write. One outstanding paint bounds the queue. The 15 Hz limit only applies to controls.
* The runner injects Space into mpv, seeks through the production Vue adapter and simulates a center click in mpv. Both inputs travel back through the bridge to Vue. The test checks playback progression, pause, resume, media credentials, absence of HLS requests and visible content in the composite.
* On Fedora x64 with unmodified mpv 0.41.0, VA-API and virtual KWin, the same PQ input produced BT.709 gamma 2.2 automatically and RGB10A2 BT.2020 PQ when forced. In one forced run 21.7 MB crossed the shared file for 125.3 MB of UI bitmaps examined. A separate short 4K run wrote 224 MB for 1.19 GB examined and coalesced 15 paints. This measures UI writes only. Electron still materializes full bitmaps, and mpv uploads the overlay.
* Before production, measure frame pacing, memory traffic and subtitle/UI brightness at 4K. Verify automatic HDR on an HDR display, scaling, resize, fullscreen, focus, complete input routing, switching media, HLS recovery and return to the catalogue. The fixed-size probe only tests the player.
