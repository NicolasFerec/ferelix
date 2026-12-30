# Shared GPU scheduling and video transcoding

## Setup and controls

Run one Ferelix API worker. The worker owns FFmpeg processes and the reservations for all physical GPUs. Expose all intended devices to the same container. For Intel and AMD, pass the DRM render nodes and grant the container user access to them. For NVIDIA, enable the NVIDIA container runtime with video, compute and utility support. Keep the driver's device visibility consistent between FFmpeg and nvidia-smi. Use the bundled Jellyfin-FFmpeg and matching ffprobe, or select a compatible system build. Keep the transcode directory on a filesystem that supports hard links and atomic rename.

Under **Dashboard → Settings → Hardware transcoding**, acceleration is on by default. Turning it off uses the CPU for new video encodes and keeps the device rules. Uncheck a GPU to move it to the disabled list. Recheck it to restore its place. To use only one GPU, disable the others.

The initial list puts integrated graphics first, then orders comparable boards by their default power limit when available. This is a coarse estimate of efficiency. Live power readings vary with the workload and do not reorder the list. Drag a handle or focus it and use the up and down keys to save a custom preference. **Restore automatic order** clears that preference and retains session limits and disabled devices.

| Control | Effect |
| --- | --- |
| Balanced | Weighs playback headroom, specialized capabilities and incremental power. |
| Maximum performance | Gives more weight to available throughput and skips energy consolidation. |
| Energy saving | Gives additional weight to keeping idle boards asleep. |
| Allow this GPU | Applies to all interfaces on the physical board. |
| GPU order | The first equally capable GPU with enough headroom takes preference. A saturated or incompatible GPU can be skipped. |
| Session limit | Zero learns from availability and driver failures. A positive value caps concurrent sessions on this board, including staged replacements. |

A settings change applies at the next assignment. Automatic mode can also move an existing stream when safe. Disabling a device does not terminate an ongoing stream. Refresh reruns active probes and may wake devices. Settings show detected codecs for information only. The strategy selector appears when at least two physical GPUs are enabled. Settings do not poll live metrics.

## How a job gets a device

1. Ferelix discovers NVENC/NVDEC, Quick Sync and VAAPI. It binds Intel probes to individual render nodes. PCI addresses combine multiple interfaces into a single reservation budget. If the PCI address is unavailable, the render node or device ID is used. Check the displayed IDs after hardware changes or container remapping.
2. FFmpeg tests encoders and decoders, then checks HDR graphs by input codec and transfer. The SDR matrix uses actual FFmpeg samples and ffprobe metadata to exercise 3840x2160 H.264, HEVC, AV1 and VP9 inputs through hardware scaling to 1080p H.264 when the required encoders and decoders exist. A passing sample establishes that particular path. Advertised profiles and small samples do not establish maximum resolution, quality or throughput. Successful real streams supplement the matrix.
3. Only a video re-encode reserves an encoder session. The scheduler accounts for the complete pipeline, including subtitle burn-in and HDR filters. It prefers a full hardware path with spare capacity. Among candidates it reserves scarce decoders and tone mapping capabilities for future requests. For example, it can leave an AV1 decoder free when another board can handle H.264.
4. Selection and reservation run without yielding on the owning event loop. Estimates use input and output pixels, frame rate, depth, HDR work, measured media seconds per elapsed second and reservations since the last sample. Driver session errors can impose a temporary ceiling. Unsupported paths are retried with a different device, software decoding plus hardware encoding or software. A failed decode graph is avoided for five minutes for that format. An encoder failure excludes the affected output codec on that interface for five minutes. A lost device excludes its interfaces for one minute.
5. Periodic reassessment runs every four seconds while video jobs are active. New requests can also trigger a buffered move before reserving the last free slot. Slowdown must persist for ten seconds. Moves and aborted attempts have a 90-second cooldown.

## Analysis and thumbnails

One scheduler owns device selection, live measurements, reservations and failure history for playback, intro detection, credits detection and thumbnail extraction. Playback takes priority. A board can serve at most one background job at a time, even when it exposes both VAAPI and Quick Sync. A new encode can still use that board. The analysis queue yields to playback and can refill a free slot while a season is still running. Set both the analysis concurrency and the server worker budget to at least two to allow two simultaneous analyses.

The scheduler checks external load when the driver exposes it. It avoids background work on boards above 65% utilization, boards with active encoding sessions and discrete GPUs reporting less than 256 MiB free. Missing utilization gets a conservative estimate. Linux CPU sampling includes the host and the container's cgroup v2 quota when available. Windows uses system CPU times. At 75% CPU load background concurrency drops and integrated GPUs are avoided. At 92% new analysis and bulk thumbnail batches wait. Recovery thresholds are 60% and 80% respectively. Interactive thumbnail requests can still fall back to software.

Vulkan inference and hardware video decoding are independent capabilities. Vulkan adapters are matched by vendor and model when known, then enumeration order for identical models. The worker refuses a missing target. A GPU without an encoder can still provide inference or decode thumbnails. Thumbnail extraction uses the selected hardware decoder and keeps final resizing and WebP compression on the CPU. A successful CPU retry after hardware failure triggers a five-minute cooldown for the affected operation. Thumbnail cooldowns also distinguish codec and bit depth. These temporary exclusions are in memory.

## Live handoff

The playhead, session ID, generation, media credential and public HLS paths stay unchanged. On POSIX, the worker can suspend the original encoder with enough published video in reserve. It seeks a second encoder to the next segment boundary in a private directory using the same media selection, audio and subtitle options, output dimensions and bitrate request. It checks the first keyframe, stream formats, video and audio packet times and A/V drift with ffprobe. It refuses to switch on a stale session, generation, PID or job status.

The worker links complete segments before atomically replacing the event playlist. The previous prefix stays readable. An HLS discontinuity marks fresh encoder headers and transport counters. Only after the switch does it retire the old process. If staging fails, it removes the candidate and resumes the original subject to normal buffer throttling. On a hardware crash recovery is best effort because the original process has already exited. A closed playlist, incompatible stream parameters, missing timestamps, insufficient buffer or an unsupported filesystem can prevent a move. An encoder change can affect visual quality at the same requested bitrate.

## Diagnostics and energy

The admin-only live endpoint is `GET /api/v1/dashboard/hardware-transcoding/live`. It includes assignments, recent per-job speed, driver readings, verified formats and up to 100 decisions. Decision and probe history are local to the worker and disappear on restart. The settings API persists `gpu_policy` in the settings row. The `gpu_policy` Alembic revision adds the JSON column. Existing rows use the default policy.

Power and memory come from Linux sysfs or nvidia-smi where available. Unavailable measurements are returned as null. An integrated GPU may report package power or shared memory. The integrated label is inferred from PCI topology and chip names. The scheduler uses estimates for wake-up cost, per-stream power and the overlap during a move. These estimates are separate from sensor readings. A board reporting runtime suspension is skipped during sampling. Driver enumeration, startup probes and explicit refreshes can wake a board.

Energy consolidation requires an already active destination with headroom, a single remaining stream on the source, at least two minutes of stable assignment, 45 seconds of buffer, five minutes left to play and an estimated saving above 8 W after considering the cost of the move. To compare strategies, use a whole-server meter for the same input sequence, playback duration, target quality and initial idle state. Include wake-up and migration, record Wh per hour played, time to first segment, stalls and dropped frames. Per-board watts alone cannot establish whole-server savings.

## Regression tests

From `server`, run `uv run pytest tests/unit/test_gpu_scheduler.py tests/integration/test_gpu_handoff.py`. The integration suite needs POSIX, FFmpeg with libx264 and AAC, and ffprobe. It uses synthetic media, simulated devices and real subprocesses. For hardware validation, check the selected interface and verified pipeline via the live endpoint, force a lower resolution on a long clip and observe the playlist and assignments through a capacity change. A one-GPU system can exercise software-to-GPU recovery by re-enabling the GPU after the software encoder has buffered enough material.

### Local validation on 2026-12-17

A Docker run on one AMD Phoenix3 iGPU exercised VAAPI on /dev/dri/renderD128. All five 4K SDR samples scaled to 1080p and encoded to H.264. A separate 100-second run started in software with the device disabled. Re-enabling it led to an automatic handoff, one discontinuity and a completed job. FFmpeg decoded the assembled output with error escalation enabled.

A synthetic 66-second 720p24 H.264/AAC clip with six-second segments was switched at 24 seconds in each direction. The final CPU-to-AMD run had consecutive audio packet boundaries at 33.936 s and video boundaries at 34.000 s on the transport timeline. The ten-second difference between video PTS and elapsed playback comes from the TS muxer. On these samples the replacement took about half a second from FFmpeg launch to validation, excluding the previous segment inspection.

Chrome with HLS.js and an Android TV API 34 emulator with Media3 1.10.1 played across the resulting discontinuities without a rebuffer or frame drop at the switch. These were local playback tests of the assembled streams. They do not measure client behavior under network congestion. The Android test used a standalone Media3 activity.

Intel, NVIDIA, cross-vendor contention, overlapping API budgets, session limits and energy trade-offs were simulated. No physical two-board migration or whole-server power comparison was performed.

### HLS startup and hardware checks

Video re-encodes target two seconds per segment for the whole EVENT playlist. Keeping a stable target allows clients to refresh in time for the next segment. A two-second opening segment with a six-second target risks running out of media before the next [playlist reload](https://www.rfc-editor.org/rfc/rfc8216#section-6.3.4). Remux and audio-only jobs retain the six-second target because they depend on source keyframes. Shorter segments increase HTTP requests and playlist size. Recent HLS reads check the cleanup state but skip refreshing the access timestamp for ten seconds.

Windows AMF with D3D11 decoding currently brings frames back to system memory. The scheduler prefers an available GPU-resident path over that hybrid path. On a single VAAPI render node without NVIDIA, the HDR probe can also try libplacebo's own Vulkan context if importing the explicitly selected one fails. It must still encode a sample for the requested codec and transfer function. Bitmap subtitles are composited after software tone mapping and before resizing.

Local measurements used FFmpeg 9.0.3 on a Ryzen 5 PRO 8640HS with Radeon 760M. The table shows median time from spawning FFmpeg to the first playlist on a synthetic 25-second H.264/AAC 1080p24 source scaled to 720p at 4 Mbit/s. Each cell represents three runs.

| Encoder | Start position | Six seconds | Two seconds |
|---|---:|---:|---:|
| libx264 | 0 s | 702 ms | 443 ms |
| libx264 | 10.5 s | 662 ms | 409 ms |
| VAAPI | 0 s | 539 ms | 303 ms |
| VAAPI | 10.5 s | 526 ms | 306 ms |

A separate Chrome check served HLS.js and the growing playlist over loopback. FFmpeg read a synthetic 720p24 clip at 4× speed and encoded 480p H.264 with libx264. Changing the segment target and file polling interval together reduced median launch-to-first-frame time from 2.19 s to 1.14 s (three runs per setting). This harness simulated polling and excluded authentication, the server database, preload and WAN latency. The final two-second run played through ten seconds without a stall or dropped frame.
