import type { Schema } from "../../web/src/tv/media";
import { capabilities } from "./platform";
import { audioSupported, recoveryRate, videoSupported } from "./probes";
export type FileInfo = Schema["MediaFileSchema"];
export async function profile(
    file: FileInfo,
    audio: number,
    sub: number,
    height: number,
    fallback: boolean,
    caps = capabilities(),
) {
    const video =
        file.video_tracks?.find((v) => v.stream_index === file.default_video_stream_index) ||
        file.video_tracks?.[0];
    const codec = video?.codec.toLowerCase();
    const hdr = !!video?.hdr10_plus || ["smpte2084", "arib-std-b67"].includes(video?.color_transfer || "");
    const uhd = (video?.width || file.width || 0) > 1920 || (video?.height || file.height || 0) > 1080;
    // Dolby Vision 10.1 has an HDR10 base layer. Never infer HDR from the model name.
    const hdr10Base = codec === "av1" && video?.dv_profile === 10 &&
        video.dv_compatibility === 1 && video.color_transfer === "smpte2084";
    const audioIndex = audio < 0 ? file.default_audio_stream_index : audio;
    const track = file.audio_tracks?.find((t) => t.stream_index === audioIndex) ??
        file.audio_tracks?.find((t) => t.is_default) ?? file.audio_tracks?.[0];
    const [compatible, copyAudio, outputRate] = await Promise.all([
        !fallback && !!video && (!uhd || caps.uhd) && (!hdr || caps.hdr) &&
            (video.dv_profile == null || hdr10Base) && videoSupported(file, video),
        !fallback && !!track && audioSupported(track),
        recoveryRate(height || 1080),
    ]);
    const pair = (Container: string, VideoCodec: string, AudioCodec: string) => ({
        Type: "Video",
        Container,
        VideoCodec,
        AudioCodec,
    });
    const audioCodec = copyAudio ? track.codec.toLowerCase() : "aac";
    const container = file.file_extension?.replace(/^\./, "").toLowerCase();
    // The HTML player can decode Opus in Matroska without an HLS remux.
    const direct = compatible && copyAudio && ["mp4", "m4v", "mkv", "ts", "m2ts"].includes(container) &&
        (audioCodec !== "opus" || container === "mp4" || container === "mkv")
        ? [pair(container, codec, audioCodec)] : [];
    // The server must retain H.264/AAC for fallback even on a failed source probe.
    const hls = [pair("mp4", "h264", "aac")];
    if (compatible) hls.push(pair("mp4", codec, ["aac", "ac3", "eac3"].includes(audioCodec) ? [...new Set(["aac", audioCodec])].join(",") : "aac"));
    const limit = height || (fallback || !compatible ? 1080 : 0);
    return {
        DeviceProfile: {
            Name: "Ferelix Samsung TV",
            Id: "tizen",
            SelectEmbeddedAudio: false,
            DirectPlayProfiles: direct,
            HlsProfiles: hls,
            CodecProfiles: [{
                Type: "Video",
                Codec: "h264",
                Conditions: [{
                    Property: "VideoFramerate", Condition: "LessThanEqual", IsRequired: true,
                    Value: String(compatible && codec === "h264" && !height ? Math.max(video.fps || 0, outputRate) : outputRate),
                }],
            }],
        },
        EnableDirectPlay: direct.length > 0,
        AllowVideoStreamCopy: compatible && !fallback,
        AllowAudioStreamCopy: copyAudio,
        VideoStreamIndex: video?.stream_index,
        AudioStreamIndex: audio < 0 ? undefined : audio,
        SubtitleStreamIndex: sub < -1 ? undefined : sub,
        RequestedResolution: limit ? { height: limit, width: Math.floor((limit * 16) / 9) } : undefined,
    };
}
