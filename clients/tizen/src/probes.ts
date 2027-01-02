import { hevcType, smoothDecoding } from "../../web/src/services/deviceProfile";
import type { FileInfo } from "./profile";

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
    // Probe the source format. The actual network URL is verified by the shared player.
    const smooth = await smoothDecoding({
        type: "file",
        video: {
            contentType, width, height, framerate,
            bitrate: track.bitrate || file.bitrate || 20000000,
            ...(transferFunction ? { transferFunction, colorGamut: "rec2020" } : {}),
        },
    });
    return smooth ?? !!document.createElement("video").canPlayType(contentType);
}

// Only constrain the recovery encoder. A 120 fps source can still play
// directly if its actual codec, resolution and rate passed the source probe.
export async function recoveryRate(height: number) {
    const supported = await smoothDecoding({
        type: "media-source",
        video: {
            contentType: height > 1080 ? 'video/mp4; codecs="avc1.640034"' : 'video/mp4; codecs="avc1.64002a"',
            width: Math.floor(height * 16 / 9), height, framerate: 60, bitrate: 12000000,
        },
    });
    return supported ? 60 : 30;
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
