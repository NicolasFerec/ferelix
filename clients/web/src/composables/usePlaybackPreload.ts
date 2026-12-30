import { watch } from "vue";
import { type MediaFile, media } from "@/api/client";
import type { TrackSelection } from "@/components/PlaybackTrackOptions.vue";
import { buildPlaybackProfile } from "@/services/deviceProfile";

type Target = { id: number; file?: MediaFile; position: number; tracks?: TrackSelection };

export function preloadWindow(time: number, duration: number, credits?: number) {
    if (time <= 0 || !Number.isFinite(duration) || duration <= 0) return false;
    return duration - time <= 60 || (credits != null && credits - time <= 60 && time <= credits + 10);
}

export function usePlaybackPreload(target: () => Target | undefined) {
    watch(
        target,
        (value, _, cleanup) => {
            if (!value?.id) return;
            const controller = new AbortController();
            const { signal } = controller;
            const token = Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
            let sent = false;
            async function prepare({ id, file, position, tracks }: Target) {
                const source = file ?? (await media.getMediaFile(id, signal));
                const videos = source.video_tracks ?? [];
                const defaultVideo = videos.find((track) => track.is_default) ?? videos[0];
                const selected = videos.find((track) => track.stream_index === tracks?.video) ?? defaultVideo;
                const audio = source.audio_tracks ?? [];
                const defaultAudio = audio.find((track) => track.is_default) ?? audio[0];
                const { profile, allowVideoStreamCopy } = await buildPlaybackProfile(selected, source.bitrate);
                if (signal.aborted || document.hidden) return;
                sent = true;
                await media.prepare(id, token, {
                    DeviceProfile: profile as unknown as Parameters<typeof media.getPlaybackInfo>[1],
                    EnableDirectStream: true,
                    EnableTranscoding: true,
                    AllowAudioStreamCopy: true,
                    PlaybackGeneration: 1,
                    IsPlayback: false,
                    AllowVideoStreamCopy: allowVideoStreamCopy,
                    EnableDirectPlay:
                        selected === defaultVideo &&
                        (tracks?.audio == null ||
                            tracks.audio === defaultAudio?.stream_index ||
                            "audioTracks" in document.createElement("video")),
                    AudioStreamIndex: tracks?.audio,
                    VideoStreamIndex: selected?.stream_index,
                    SubtitleStreamIndex: tracks?.subtitle,
                    StartTimeSeconds: position,
                });
            }
            const timer = setTimeout(() => {
                if (!document.hidden) void prepare(value).catch(() => {});
            }, 1500);
            cleanup(() => {
                clearTimeout(timer);
                controller.abort();
                if (sent) void media.cancelPreparation(token).catch(() => {});
            });
        },
        { immediate: true, deep: true },
    );
}
