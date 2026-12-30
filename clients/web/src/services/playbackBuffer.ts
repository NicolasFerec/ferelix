import type Hls from "hls.js";
import { h, render } from "vue";
import { type ItemDetail, type MediaFile, media } from "@/api/client";
import type { components } from "@/api/types";
import type { TrackSelection } from "@/components/PlaybackTrackOptions.vue";
import { account } from "./accounts";

type Grant = components["schemas"]["BufferedPlayback"];
export type BufferedVideo = {
    host: HTMLElement;
    video: HTMLVideoElement;
    hls?: Hls;
    file: MediaFile;
    detail: ItemDetail | null;
    grant: Grant;
    position: number;
    tracks?: TrackSelection;
    owner: string;
    token: string;
    expires: number;
};

// Closing a session may take seconds while FFmpeg exits. The server declines
// speculative work during that interval. Only preloading waits, never Play.
const closing = new Set<Promise<void>>();
export function trackPlaybackClose(request: Promise<void>) {
    closing.add(request);
    const remove = () => closing.delete(request);
    void request.then(remove, remove);
    return request;
}

export async function waitForPlaybackClose() {
    await Promise.allSettled([...closing]);
}

let pending: BufferedVideo | undefined;
let expiry: ReturnType<typeof setTimeout>;

function discard(value: BufferedVideo) {
    if (pending !== value) return;
    pending = undefined;
    clearTimeout(expiry);
    value.hls?.destroy();
    value.video.pause();
    value.video.removeAttribute("src");
    value.video.load();
    render(null, value.host);
}

export function leaveBuffer(token: string) {
    const value = pending;
    if (!value || value.token !== token) return;
    // Vue unmounts the detail route just before mounting the player.
    setTimeout(() => discard(value), 0);
}

export function takeBuffer(id: number, item: number | undefined, position: number | undefined, tracks: TrackSelection) {
    const value = pending;
    if (
        !value ||
        value.file.id !== id ||
        value.owner !== account()?.session_id ||
        (item && value.detail?.id !== item) ||
        (position != null && position !== value.position) ||
        value.tracks?.audio !== tracks.audio ||
        value.tracks?.video !== tracks.video ||
        value.tracks?.subtitle !== tracks.subtitle ||
        value.expires <= Date.now() ||
        value.video.error ||
        value.video.seeking ||
        value.video.readyState < 3
    )
        return;
    pending = undefined;
    clearTimeout(expiry);
    return value;
}

export async function bufferVideo(value: Omit<BufferedVideo, "host" | "video" | "expires">, signal: AbortSignal) {
    if (signal.aborted || value.owner !== account()?.session_id) return;
    const { id, media_access_token, job_id } = value.grant;
    const access = { sessionId: id, token: media_access_token };
    if (pending) discard(pending);
    const host = document.createElement("div");
    render(h("video", { playsinline: true, crossorigin: "anonymous", preload: "auto" }), host);
    const video = host.firstElementChild as HTMLVideoElement;
    const entry: BufferedVideo = { ...value, host, video, expires: Date.now() + 80000 };
    pending = entry;
    expiry = setTimeout(() => discard(entry), 80000);
    try {
        if (job_id) {
            const url = media.getHlsPlaylistUrl(job_id, access);
            const { default: Hls } = await import("hls.js");
            if (pending !== entry) return;
            if (Hls.isSupported()) {
                const hls = new Hls({
                    startPosition: 0,
                    maxBufferLength: 4,
                    maxMaxBufferLength: 6,
                    lowLatencyMode: false,
                    testBandwidth: false,
                });
                entry.hls = hls;
                hls.on(Hls.Events.ERROR, (_, data) => {
                    if (data.fatal) discard(entry);
                });
                hls.loadSource(url);
                hls.attachMedia(video);
            } else if (video.canPlayType("application/vnd.apple.mpegurl")) video.src = url;
            else discard(entry);
        } else {
            video.src = media.getDirectStreamUrl(value.file.id, access);
            if (value.position) video.currentTime = value.position;
        }
    } catch {
        discard(entry);
    }
}
