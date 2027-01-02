import { hevcType, smoothDecoding } from "../../web/src/services/deviceProfile";
import type { FileInfo } from "./profile";

const samples = new Map<string, Promise<boolean | undefined>>();

// Only use a separate player. Preloading a detail page must never close the active movie.
function prepareSample(name: string) {
    const store = window.webapis?.avplaystore;
    if (!store || location.protocol !== "file:") return undefined;
    const existing = samples.get(name);
    if (existing) return existing;
    const result = new Promise<boolean | undefined>((resolve) => {
        let player: ReturnType<typeof store.getPlayer> | undefined;
        let done = false;
        const timer = setTimeout(() => finish(undefined), 1800);
        function finish(value: boolean | undefined) {
            if (done) return;
            done = true;
            clearTimeout(timer);
            try {
                player?.close();
            } catch {
                // A failed open can leave the probe in NONE.
            }
            resolve(value);
        }
        try {
            player = store.getPlayer();
            player.open(new URL("./probes/" + name + ".mp4", location.href).href);
            player.prepareAsync(() => finish(true), () => finish(false));
        } catch {
            finish(undefined);
        }
    });
    samples.set(name, result);
    void result.then((value) => {
        if (value === undefined) samples.delete(name);
    });
    return result;
}

export async function videoSupported(file: FileInfo, track: FileInfo["video_tracks"][number]) {
    const codec = track.codec.toLowerCase();
    const depth = track.bit_depth || 8;
    const width = track.width || file.width || 1920;
    const height = track.height || file.height || 1080;
    const framerate = track.fps || 24;
    const uhd = width > 1920 || height > 1080;
    const types: Record<string, string> = {
        h264: 'video/mp4; codecs="avc1.64' + (uhd ? "0033" : "0028") + '"',
        hevc: hevcType(depth > 8, { ...track, width, height }),
        av1: 'video/mp4; codecs="av01.0.' + (uhd ? "12" : "08") + 'M.' + (depth > 8 ? "10" : "08") + '"',
    };
    const contentType = types[codec];
    if (!contentType || ![8, 10].includes(depth) || (codec === "h264" && depth > 8)) return false;
    const transferFunction = track.color_transfer === "arib-std-b67" ? "hlg"
        : track.color_transfer === "smpte2084" || track.hdr10_plus ? "pq" : undefined;
    const [native, smooth] = await Promise.all([
        width <= 3840 && height <= 2160 && framerate <= 30
            ? prepareSample(codec + "-" + depth + "-" + (uhd ? "3840x2160" : "1920x1080"))
            : undefined,
        smoothDecoding({
            type: "file",
            video: {
                contentType, width, height, framerate,
                bitrate: track.bitrate || file.bitrate || 20000000,
                ...(transferFunction ? { transferFunction, colorGamut: "rec2020" } : {}),
            },
        }),
    ]);
    // AVPlay can support codecs that Chromium cannot expose to a video element.
    return native ?? smooth ?? !!document.createElement("video").canPlayType(contentType);
}

export async function audioSupported(track: FileInfo["audio_tracks"][number]) {
    const types: Record<string, string> = {
        aac: 'audio/mp4; codecs="mp4a.40.2"', ac3: 'audio/mp4; codecs="ac-3"',
        eac3: 'audio/mp4; codecs="ec-3"', mp3: "audio/mpeg", opus: 'audio/mp4; codecs="opus"',
    };
    const contentType = types[track.codec.toLowerCase()];
    if (!contentType) return false;
    return (await smoothDecoding({
        type: "file",
        audio: { contentType, channels: String(track.channels || 2), bitrate: track.bitrate || 192000, samplerate: track.sample_rate || 48000 },
    })) ?? !!document.createElement("audio").canPlayType(contentType);
}
