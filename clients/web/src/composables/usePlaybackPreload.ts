import { watch } from "vue";
import { type ItemDetail, items, type MediaFile, media } from "@/api/client";
import type { TrackSelection } from "@/components/PlaybackTrackOptions.vue";
import { account } from "@/services/accounts";
import { buildPlaybackProfile } from "@/services/deviceProfile";
import { bufferVideo, leaveBuffer, waitForPlaybackClose } from "@/services/playbackBuffer";

let warmPlayer: (() => void) | undefined;
export function registerPlayerPreload(warm: () => void) {
    warmPlayer = warm;
}

type Target = {
    id: number;
    itemId?: number;
    detail?: ItemDetail | null;
    file?: MediaFile;
    position: number;
    tracks?: TrackSelection;
};

export function preloadWindow(time: number, duration: number, credits?: number) {
    if (time <= 0 || !Number.isFinite(duration) || duration <= 0) return false;
    return duration - time <= 60 || (credits != null && credits - time <= 60 && time <= credits + 10);
}

type Preparation = (source: MediaFile, tracks?: TrackSelection) => Promise<Parameters<typeof media.prepare>[2]>;
export function usePlaybackPreload(target: () => Target | undefined, serverOnly?: Preparation) {
    watch(
        target,
        (value, _, cleanup) => {
            if (!value?.id) return;
            const controller = new AbortController();
            const { signal } = controller;
            const token = Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
            let sent = false;
            async function prepare({ id, file, position, tracks, itemId, detail: cached }: Target) {
                const source = file ?? (await media.getMediaFile(id, signal));
                if (serverOnly) {
                    const body = await serverOnly(source, tracks);
                    await waitForPlaybackClose();
                    if (signal.aborted || document.hidden) return;
                    sent = true;
                    await media.prepare(
                        id,
                        token,
                        { ...body, IsPlayback: false, StartTimeSeconds: position, PlaybackGeneration: 1 },
                        false,
                    );
                    if (signal.aborted) await media.cancelPreparation(token);
                    return;
                }
                const videos = source.video_tracks ?? [];
                const defaultVideo = videos.find((track) => track.is_default) ?? videos[0];
                const selected = videos.find((track) => track.stream_index === tracks?.video) ?? defaultVideo;
                const audio = source.audio_tracks ?? [];
                const defaultAudio = audio.find((track) => track.is_default) ?? audio[0];
                const { profile, allowVideoStreamCopy } = await buildPlaybackProfile(selected, source.bitrate);
                await waitForPlaybackClose();
                if (signal.aborted || document.hidden) return;
                sent = true;
                const owner = account()?.session_id;
                const grant = await media.prepare(
                    id,
                    token,
                    {
                        DeviceProfile: profile as unknown as Parameters<typeof media.getPlaybackInfo>[1],
                        EnableDirectStream: true,
                        EnableTranscoding: true,
                        AllowAudioStreamCopy: true,
                        PlaybackGeneration: 1,
                        IsPlayback: false,
                        AllowVideoStreamCopy: allowVideoStreamCopy,
                        EnableDirectPlay:
                            selected === defaultVideo &&
                            (window.ferelixDesktop != null ||
                                tracks?.audio == null ||
                                tracks.audio === defaultAudio?.stream_index ||
                                "audioTracks" in document.createElement("video")),
                        AudioStreamIndex: tracks?.audio,
                        VideoStreamIndex: selected?.stream_index,
                        SubtitleStreamIndex: tracks?.subtitle,
                        StartTimeSeconds: position,
                    },
                    ...(window.ferelixDesktop ? ([false] as const) : ([] as const)),
                );
                if (window.ferelixDesktop || !grant || !owner || signal.aborted) return;
                warmPlayer?.();
                const item = itemId ?? source.item_id;
                const detail = cached ?? (item ? await items.get(item, signal) : await items.forFile(id, signal));
                await bufferVideo(
                    { file: source, detail, tracks: { ...tracks }, token, owner, grant, position },
                    signal,
                );
            }
            let timer: ReturnType<typeof setTimeout>;
            let preparing = false;
            const schedule = () => {
                clearTimeout(timer);
                if (document.hidden || preparing || sent) return;
                timer = setTimeout(
                    async () => {
                        preparing = true;
                        try {
                            await prepare(value);
                        } catch {
                            // A speculative request must never prevent normal playback.
                        } finally {
                            preparing = false;
                        }
                    },
                    serverOnly ? 500 : 200,
                );
            };
            document.addEventListener("visibilitychange", schedule);
            schedule();
            cleanup(() => {
                document.removeEventListener("visibilitychange", schedule);
                clearTimeout(timer);
                controller.abort();
                if (!serverOnly) leaveBuffer(token);
                if (sent) void media.cancelPreparation(token).catch(() => {});
            });
        },
        { immediate: true, deep: true },
    );
}
