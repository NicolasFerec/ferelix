import { reactive, shallowRef } from "vue";
import { media as files, mediaSessionUrl, type PlaybackInfoResponse } from "../api/client";
import { playbackSource, usePlaybackSession } from "../composables/usePlaybackSession";
import { account as currentAccount } from "../services/accounts";
import { playbackMutation, waitForHlsReady } from "../services/playerPlayback";

import { segmentAt } from "../services/segments";
import { playbackProfile, rendering } from "./delivery";
import type { Schema } from "./media";
import { type FileInfo, runtime } from "./runtime";
import { parseVtt } from "./subtitles";

function status(error: unknown) {
    return (error as { status?: number })?.status ?? 0;
}

class SessionEnded extends Error {}

export function playback(
    video: HTMLVideoElement,
    item: number,
    fileId: number,
    at: number,
    end: () => void,
    from?: number,
    options: { videoIndex?: number; audio?: number; sub?: number; preloaded?: FileInfo } = {},
) {
    const state = reactive({
        position: at,
        paused: false,
        waiting: true,
        buffered: 0,
        bufferProgress: undefined as number | undefined,
        failed: false,
        caption: "",
        audio: options.audio ?? -1,
        sub: options.sub ?? -2,
        videoIndex: options.videoIndex,
        heights: [] as number[],
        height: 0,
        skip: 0,
        skipLabel: "",
        undo: undefined as number | undefined,
        method: "",
    });
    const file = shallowRef<FileInfo | undefined>(options.preloaded?.id === fileId ? options.preloaded : undefined);
    const consumed = new Set<string>();
    let undoTimer: number | undefined;
    let awaitingLanding = false;
    function resetUndo() {
        clearTimeout(undoTimer);
        state.undo = undefined;
        awaitingLanding = false;
    }
    let timeline: PlaybackInfoResponse | undefined;
    function segmentAtTime(time: number) {
        return segmentAt(
            timeline?.MediaSegments ?? [],
            timeline?.SkipPreferences ?? undefined,
            time,
            file.value?.duration || 0,
            consumed,
            state.paused,
        );
    }
    function seek(to: number) {
        if (to < state.position) {
            const replay = segmentAtTime(to);
            if (replay) consumed.add(replay.key);
        }
        resetUndo();
        start(to);
    }
    const device = runtime.engine(video);
    const owner = currentAccount()?.session_id;
    const lease = usePlaybackSession();
    const lifetime = new AbortController();
    let epoch = 0,
        closed = false,
        ready = false;
    let appliedPause = false;
    let job: string | undefined, source: Schema["StreamInfo"] | undefined;
    let tail = Promise.resolve();
    let timer: number, deadline: number;
    let loading: AbortController | undefined;
    function media(path: string) {
        return mediaSessionUrl(path, lease.access.value);
    }
    function fail() {
        if (closed) return;
        ++epoch;
        clearTimeout(deadline);
        loading?.abort();
        device.close();
        ready = false;
        state.waiting = false;
        state.failed = true;
        void enqueue(async () => {
            try {
                await release();
            } catch {
                /* Server expires abandoned sessions. */
            }
        });
    }
    function enqueue(work: () => Promise<void>) {
        tail = tail.then(work).catch(fail);
        return tail;
    }
    async function beat() {
        if (!lease.id.value || !source || currentAccount()?.session_id !== owner) return;
        const result = await lease.heartbeat({
            positionSeconds: state.position,
            durationSeconds: file.value?.duration,
            isPaused: state.paused,
            isBuffering: state.waiting,
            playMethod: source.PlayMethod,
            transcodingType: source.TranscodingType,
            transcodingJobId: job,
            audioStreamIndex: source.AudioStreamIndex,
            videoStreamIndex: source.VideoStreamIndex,
            subtitleStreamIndex: source.SubtitleStreamIndex,
        });
        if (result.kicked || result.session.status !== "active") throw new SessionEnded();
    }
    async function release() {
        if (currentAccount()?.session_id === owner) await lease.close();
    }
    function close() {
        if (closed) return tail;
        closed = true;
        lifetime.abort();
        resetUndo();
        ++epoch;
        clearInterval(timer);
        clearTimeout(deadline);
        loading?.abort();
        device.close();
        return enqueue(async () => {
            try {
                if (ready) await beat();
            } finally {
                await release();
            }
        });
    }
    function start(at = state.position, fallback = false) {
        if (closed) return;
        const id = ++epoch;
        const current = () => epoch === id && !closed;
        loading?.abort();
        loading = new AbortController();
        const signal = loading.signal;
        clearTimeout(deadline);
        ready = false;
        device.close();
        Object.assign(state, {
            position: Math.max(0, at),
            failed: false,
            waiting: true,
            buffered: 0,
            bufferProgress: undefined,
            caption: "",
            skip: 0,
        });
        function retry() {
            if (!current()) return;
            if (fallback) fail();
            else start(state.position, true);
        }
        enqueue(async () => {
            if (!current()) return;
            try {
                if (!file.value) {
                    const data = await files.getMediaFile(fileId, lifetime.signal);
                    file.value = data;
                }
                if (!current()) return;
                const f = file.value;
                const session = await lease.open(
                    {
                        mediaFileId: fileId,
                        itemId: item || undefined,
                        durationSeconds: f.duration,
                        continuationFromItemId: from,
                    },
                    lifetime.signal,
                );
                if (!current()) return;
                const body = (await playbackProfile(
                    f,
                    state.videoIndex,
                    state.audio,
                    state.sub,
                    state.height,
                    fallback,
                )) as Schema["PlaybackInfoRequest"];
                if (!current()) return;
                const info = await lease.negotiate(fileId, body.DeviceProfile, {
                    allowAudioStreamCopy: body.AllowAudioStreamCopy,
                    allowVideoStreamCopy: body.AllowVideoStreamCopy,
                    enableDirectPlay: body.EnableDirectPlay,
                    enableDirectStream: body.EnableDirectStream,
                    audioStreamIndex: body.AudioStreamIndex ?? undefined,
                    videoStreamIndex: body.VideoStreamIndex ?? undefined,
                    subtitleStreamIndex: body.SubtitleStreamIndex ?? undefined,
                    requestedResolution: body.RequestedResolution as { width: number; height: number } | undefined,
                    signal,
                });
                if (!current()) return;
                timeline = info;
                const plan = playbackSource(info);
                const result = await playbackMutation(
                    (requestSignal) =>
                        files.startStream(
                            fileId,
                            {
                                ...body,
                                PlaybackSessionId: session,
                                PlaybackGeneration: lease.nextGeneration(),
                                StartTimeSeconds: state.position,
                            },
                            requestSignal,
                        ),
                    fail,
                );
                if (!current()) return;
                source = plan;
                state.videoIndex = plan.VideoStreamIndex ?? state.videoIndex;
                state.heights = (plan.AvailableResolutions ?? [])
                    .filter((r) => !r.is_original)
                    .map((r) => Number(r.height))
                    .filter((n) => Number.isFinite(n) && n > 0);
                state.audio = plan.AudioStreamIndex ?? state.audio;
                state.sub = plan.SubtitleStreamIndex ?? (state.sub === -2 ? -1 : state.sub);
                state.method = plan.PlayMethod;
                job = result.job_id;
                const offset = job ? state.position : 0;
                const url = media(job ? result.playlist_url : result.url);
                deadline = window.setTimeout(retry, 45000);
                if (job) await waitForHlsReady(job, undefined, 45000, signal, lease.access.value);
                if (!current()) return;
                let cues: ReturnType<typeof parseVtt> = [];
                if (plan.SubtitleUrl) {
                    const res = await fetch(media(plan.SubtitleUrl), { signal });
                    if (!res.ok) throw Error("Subtitles");
                    cues = parseVtt(await res.text());
                }
                if (!current()) return;
                ready = true;
                appliedPause = state.paused;
                device.open(
                    url,
                    state.position - offset,
                    state.paused,
                    {
                        time: (seconds) => {
                            if (!current()) return;
                            const time = offset + seconds;
                            state.position = time;
                            const captionTime = time - rendering.value.delay / 1000;
                            state.caption = cues.find((c) => c.start <= captionTime && captionTime < c.end)?.text || "";
                            if (awaitingLanding) {
                                awaitingLanding = false;
                                undoTimer = window.setTimeout(resetUndo, 5000);
                            }
                            const segment = segmentAtTime(time);
                            state.skip = segment?.to ?? 0;
                            state.skipLabel = segment?.kind === "credits" ? "skipCredits" : "skipIntro";
                            if (segment?.automatic && state.undo == null) {
                                consumed.add(segment.key);
                                state.undo = time;
                                awaitingLanding = true;
                                start(segment.to);
                            }
                        },
                        bufferedUntil: (seconds) => {
                            if (current()) state.buffered = offset + seconds;
                        },
                        bufferProgress: (percent) => {
                            if (current()) state.bufferProgress = Math.max(0, Math.min(100, percent));
                        },
                        buffering: (value) => {
                            if (!current()) return;
                            state.waiting = value;
                            state.bufferProgress = undefined;
                            clearTimeout(deadline);
                            if (value) deadline = window.setTimeout(retry, 30000);
                            else pause(state.paused);
                        },
                        end: () => {
                            if (current()) {
                                state.position = f.duration || state.position;
                                end();
                            }
                        },
                        error: retry,
                    },
                    !!job,
                );
                if (current()) {
                    try {
                        await beat();
                    } catch (error) {
                        if (error instanceof SessionEnded || (status(error) > 0 && status(error) < 500)) throw error;
                        // Temporary connectivity loss is retried by the regular heartbeat.
                    }
                }
            } catch (e) {
                if (current()) {
                    if (job && !(status(e) || e instanceof SessionEnded)) retry();
                    else fail();
                }
            }
        });
    }
    function pause(value = !state.paused) {
        if (closed) return;
        state.paused = value;
        if (!ready || state.waiting || value === appliedPause) return;
        try {
            appliedPause = value;
            device.pause(value);
        } catch {
            fail();
        }
    }
    let pending = false;
    timer = window.setInterval(() => {
        if (!ready || closed || pending) return;
        pending = true;
        const id = epoch;
        enqueue(async () => {
            if (id !== epoch) return;
            try {
                await beat();
            } catch (e) {
                if (id !== epoch) return;
                if (job && [404, 409].includes(status(e))) start();
                else if (e instanceof SessionEnded || (status(e) > 0 && status(e) < 500)) fail();
            }
        }).finally(() => {
            pending = false;
        });
    }, 5000);
    start();
    return { state, file, start: seek, close, pause, sessionId: () => lease.id.value ?? "" };
}
