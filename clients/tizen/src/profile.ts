import type { Schema } from "../../web/src/tv/media";
import { capabilities } from "./platform";
export type FileInfo = Schema["MediaFileSchema"];
export function profile(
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
    const high = caps.uhd && codec !== "h264";
    const compatible =
        !!video &&
        (!hdr || caps.hdr) &&
        video.dv_profile == null &&
        (video.bit_depth || 8) <= (codec === "h264" ? 8 : 10) &&
        (video.width || file.width || 0) <= (high ? 3840 : 1920) &&
        (video.height || file.height || 0) <= (high ? 2160 : 1080) &&
        (video.fps || 0) <= 60;
    const pair = (Container: string, VideoCodec: string, AudioCodec: string) => ({
        Type: "Video",
        Container,
        VideoCodec,
        AudioCodec,
    });
    const direct = [pair("mp4,m4v,mkv,ts,m2ts", "h264,hevc", "aac,ac3,eac3,mp3")];
    if (caps.av1) direct.push(pair("mp4,mkv", "av1", "aac,ac3,eac3"));
    const limit = height || (fallback || !compatible ? 1080 : 0);
    return {
        DeviceProfile: {
            Name: "Ferelix Samsung TV",
            Id: "tizen",
            SelectEmbeddedAudio: false,
            DirectPlayProfiles: direct,
            CodecProfiles: [{
                Type: "Video",
                Codec: "h264,hevc,av1",
                Conditions: [{ Property: "VideoFramerate", Condition: "LessThanEqual", Value: "60", IsRequired: true }],
            }],
            HlsProfiles: [pair("mp4", "h264,hevc", "aac,ac3,eac3")],
        },
        EnableDirectPlay: !fallback,
        AllowVideoStreamCopy: compatible && !fallback,
        AllowAudioStreamCopy: !fallback,
        VideoStreamIndex: video?.stream_index,
        AudioStreamIndex: audio < 0 ? undefined : audio,
        SubtitleStreamIndex: sub < -1 ? undefined : sub,
        RequestedResolution: limit ? { height: limit, width: Math.floor((limit * 16) / 9) } : undefined,
    };
}
