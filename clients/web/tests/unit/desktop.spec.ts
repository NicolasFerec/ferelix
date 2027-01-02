import { describe, expect, it, vi } from "vitest";
import { nativeProfile } from "@/services/desktop";
import type { DeviceProfile } from "@/services/deviceProfile";

describe("desktop playback", () => {
    it("keeps the browser HLS profile separate from native DirectPlay", () => {
        const web = {
            CodecProfiles: [{ Type: "Video", Codec: "hevc", Conditions: [] }],
            HlsProfiles: [{ Container: "mp4", Type: "Video", VideoCodec: "h264" }],
        } as DeviceProfile;
        const result = nativeProfile(web, ["hevc", "dts"], "linux");
        expect(result.SelectEmbeddedAudio).toBe(true);
        expect(result.DirectPlayProfiles[0].Container.split(",")).toContain("mkv");
        expect(result.DirectPlayProfiles[0].VideoCodec).toContain("hevc");
        expect(result.SubtitleProfiles).toContainEqual({ Format: "hdmv_pgs_subtitle", Method: "Embed" });
        expect(result.DirectPlayCodecProfiles).toEqual([]);
        expect(result.CodecProfiles).toBe(web.CodecProfiles);
        expect(result.HlsProfiles).toBe(web.HlsProfiles);
        expect(web.DirectPlayProfiles).toBeUndefined();
    });
    it("ignores stale playback and releases the surface before HLS fallback", async () => {
        let receive: (state: Record<string, unknown>) => void;
        const control = vi.fn().mockResolvedValue(true);
        const off = vi.fn();
        const play = vi.fn().mockResolvedValue(undefined);
        vi.stubGlobal("ferelixDesktop", {
            control,
            play,
            listen: (fn) => {
                receive = fn;
                return off;
            },
        });
        vi.resetModules();
        try {
            const { attachNative } = await import("@/services/desktop");
            const video = document.createElement("video");
            const original = video.play;
            const failure = vi.fn();
            const native = attachNative(video, { position: 9 }, failure);
            const { id } = play.mock.calls[0][0];
            receive({ id: "old", events: ["error"] });
            expect(failure).not.toHaveBeenCalled();
            receive({ id, events: ["loaded"], paused: true, time: 9, duration: 20, videoWidth: 480 });
            const progress = vi.fn();
            video.addEventListener("progress", progress);
            receive({ id, events: [], paused: true, time: 9, duration: 20, videoWidth: 480, cacheSeconds: 4 });
            expect(progress).toHaveBeenCalledOnce();
            expect(video.buffered.start(0)).toBe(9);
            expect(video.buffered.end(0)).toBe(13);
            receive({ id, events: [], paused: true, time: 9, duration: 20, videoWidth: 480, cacheSeconds: 99 });
            expect(video.buffered.end(0)).toBe(20);
            expect(video.duration).toBe(20);
            expect(video.videoWidth).toBe(480);
            receive({ id, events: ["ended"], paused: true, time: 20, duration: 20 });
            expect(video.ended).toBe(true);
            video.currentTime = 14;
            expect(video.buffered.length).toBe(0);
            expect(video.ended).toBe(false);
            receive({ id, events: [], paused: false, time: 15, duration: 20 });
            expect(video.currentTime).toBe(15);
            expect(control).toHaveBeenCalledWith(id, "seek", 14);
            const close = vi.fn();
            video.addEventListener("native-close", close);
            receive({ id, events: ["close"] });
            expect(close).toHaveBeenCalledOnce();
            expect(video.currentTime).toBe(15);
            expect(video.ended).toBe(false);
            expect(failure).not.toHaveBeenCalled();
            receive({ id, events: ["error"] });
            expect(failure).toHaveBeenCalledOnce();
            native.dispose();
            expect(Object.hasOwn(video, "buffered")).toBe(false);
            expect(video.play).toBe(original);
            expect(video.videoWidth).toBe(0);
            expect(control).toHaveBeenCalledWith(id, "stop", undefined);
            expect(off).toHaveBeenCalledOnce();
        } finally {
            vi.unstubAllGlobals();
            vi.resetModules();
        }
    });
});
