import { ref } from "vue";
import { type FileInfo, runtime } from "./runtime";

export const sizes = [100, 125, 150, 75];
export const delays = [0, 250, 500, 1000, 2000, -2000, -1000, -500, -250];
export const rendering = ref({
    size: Number(localStorage.getItem("tv.caption.size")) || 100,
    delay: Number(localStorage.getItem("tv.caption.delay")) || 0,
    burn: localStorage.getItem("tv.caption.burn") === "true",
});
export function storeRendering() {
    for (const [key, value] of Object.entries(rendering.value))
        localStorage.setItem("tv.caption." + key, String(value));
}
export async function playbackProfile(
    file: FileInfo,
    video: number | undefined,
    audio: number,
    sub: number,
    height: number,
    fallback: boolean,
) {
    const selected =
        video != null && file.video_tracks?.some((t) => t.stream_index === video)
            ? { ...file, default_video_stream_index: video }
            : file;
    const body = await runtime.profile(selected, audio, sub, height, fallback);
    if (!rendering.value.burn || !("DeviceProfile" in body) || typeof body.DeviceProfile !== "object") return body;
    const SubtitleProfiles = [
        "ass",
        "ssa",
        "subrip",
        "srt",
        "webvtt",
        "mov_text",
        "hdmv_pgs_subtitle",
        "dvd_subtitle",
    ].map((Format) => ({ Format, Method: "Encode" }));
    return { ...body, DeviceProfile: { ...body.DeviceProfile, SubtitleProfiles } };
}
