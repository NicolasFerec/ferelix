import Hls from "hls.js";
import { buildPlaybackProfile } from "../services/deviceProfile";
import type { Events, FileInfo } from "./runtime";

export async function profile(file: FileInfo, audio: number, sub: number, height: number, fallback: boolean) {
    const video =
        file.video_tracks?.find((v) => v.stream_index === file.default_video_stream_index) ?? file.video_tracks?.[0];
    const { profile, allowVideoStreamCopy } = await buildPlaybackProfile(video, file.bitrate);
    return {
        DeviceProfile: profile,
        EnableDirectPlay: !fallback,
        AllowVideoStreamCopy: allowVideoStreamCopy && !fallback,
        AllowAudioStreamCopy: !fallback,
        VideoStreamIndex: video?.stream_index,
        AudioStreamIndex: audio < 0 ? undefined : audio,
        SubtitleStreamIndex: sub < -1 ? undefined : sub,
        RequestedResolution: height ? { height, width: Math.floor((height * 16) / 9) } : undefined,
    };
}

export function engine(video: HTMLVideoElement, options: { enableWorker?: boolean; lowLatencyMode?: boolean } = {}) {
    let hls: Hls | undefined;
    let active: Events | undefined;
    function close() {
        if (!active) return;
        active = undefined;
        video.onprogress =
            video.onended =
            video.onerror =
            video.ontimeupdate =
            video.onwaiting =
            video.onplaying =
                null;
        hls?.destroy();
        hls = undefined;
        video.removeAttribute("src");
        video.load();
    }
    function pause(value: boolean) {
        const events = active;
        if (!events) return;
        if (value) video.pause();
        else
            void video.play().catch(() => {
                if (events === active) events.error();
            });
    }
    function open(url: string, at: number, paused: boolean, events: Events, playlist: boolean) {
        close();
        active = events;
        video.onended = events.end;
        video.onerror = events.error;
        function reportBuffer() {
            const ranges = video.buffered;
            for (let i = 0; i < ranges.length; i++) {
                if (ranges.start(i) <= video.currentTime && video.currentTime <= ranges.end(i)) {
                    events.bufferedUntil?.(ranges.end(i));
                    return;
                }
            }
            events.bufferedUntil?.(video.currentTime);
        }
        video.onprogress = reportBuffer;
        video.ontimeupdate = () => {
            events.time(video.currentTime);
            reportBuffer();
        };
        video.onwaiting = () => events.buffering(true);
        video.onplaying = () => events.buffering(false);
        if (playlist && Hls.isSupported()) {
            hls = new Hls({ ...options, startPosition: at });
            hls.on(Hls.Events.ERROR, (_, data) => {
                if (active === events && data.fatal) events.error();
            });
            hls.loadSource(url);
            if (active !== events) return;
            hls.attachMedia(video);
            if (active !== events) return;
        } else {
            video.src = url;
            video.currentTime = at;
        }
        if (paused) events.buffering(false);
        else pause(false);
    }
    return { open, close, pause };
}
