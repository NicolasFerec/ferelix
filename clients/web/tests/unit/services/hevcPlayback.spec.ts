import { afterEach, describe, expect, it, vi } from "vitest";
import { buildDeviceProfile, buildPlaybackProfile, probeHDRSupport, probeHevcPlayback } from "@/services/deviceProfile";

afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
});

describe("HEVC HLS capabilities", () => {
    it("requires fragmented MP4 MediaSource support", async () => {
        const decodingInfo = vi.fn();
        vi.stubGlobal("MediaSource", { isTypeSupported: () => false });
        vi.stubGlobal("navigator", { mediaCapabilities: { decodingInfo } });
        expect(await probeHevcPlayback()).toEqual({ main: false, main10: false });
        expect(decodingInfo).not.toHaveBeenCalled();
    });

    it("distinguishes Main from Main 10 and checks 4K decoding", async () => {
        vi.stubGlobal("MediaSource", { isTypeSupported: () => true });
        const decodingInfo = vi.fn(async (config: MediaDecodingConfiguration) => ({
            supported: config.video?.contentType.includes(".1.6.") ?? false,
        }));
        vi.stubGlobal("navigator", { mediaCapabilities: { decodingInfo } });
        expect(await probeHevcPlayback()).toEqual({ main: true, main10: false });
        expect(decodingInfo).toHaveBeenCalledWith(
            expect.objectContaining({
                type: "media-source",
                video: expect.objectContaining({ width: 3840, height: 2160 }),
            }),
        );
    });

    it("does not promise hvc1 remux to an hev1-only decoder", async () => {
        vi.stubGlobal("MediaSource", { isTypeSupported: (type: string) => type.includes("hev1") });
        vi.stubGlobal("navigator", { mediaCapabilities: { decodingInfo: async () => ({ supported: true }) } });
        expect(await probeHevcPlayback()).toEqual({ main: false, main10: false });
    });

    it("preserves native HLS playback when MediaSource is unavailable", async () => {
        vi.stubGlobal("MediaSource", undefined);
        vi.spyOn(HTMLMediaElement.prototype, "canPlayType").mockReturnValue("probably");
        const decodingInfo = vi.fn(async () => ({ supported: true }));
        vi.stubGlobal("navigator", { mediaCapabilities: { decodingInfo } });
        expect(await probeHevcPlayback()).toEqual({ main: true, main10: true });
        expect(decodingInfo).toHaveBeenCalledWith(expect.objectContaining({ type: "file" }));
    });

    it("keeps unsupported or rejected decoders on the transcode path", async () => {
        vi.stubGlobal("MediaSource", { isTypeSupported: () => true });
        vi.stubGlobal("navigator", {
            mediaCapabilities: {
                decodingInfo: async () => {
                    throw new Error("unsupported");
                },
            },
        });
        expect(await probeHevcPlayback()).toEqual({ main: false, main10: false });
    });
});

describe("HDR evidence", () => {
    it("does not advertise HDR from Main10 or a wide-gamut screen alone", async () => {
        const decodingInfo = vi.fn();
        vi.stubGlobal("navigator", { mediaCapabilities: { decodingInfo } });
        vi.spyOn(window, "matchMedia").mockImplementation(
            (query) => ({ matches: query.includes("color-gamut") }) as MediaQueryList,
        );
        expect(await probeHDRSupport(true)).toMatchObject({
            hdr10: false,
            hlg: false,
            bitDepth10: true,
            wideColorGamut: true,
        });
        expect(decodingInfo).not.toHaveBeenCalled();
    });
    it("distinguishes PQ from HLG decoding on an HDR display", async () => {
        vi.spyOn(window, "matchMedia").mockReturnValue({ matches: true } as MediaQueryList);
        vi.stubGlobal("MediaSource", { isTypeSupported: () => true });
        const decodingInfo = vi.fn(async (config: MediaDecodingConfiguration) => ({
            supported: config.video?.transferFunction === "pq",
            smooth: true,
        }));
        vi.stubGlobal("navigator", { mediaCapabilities: { decodingInfo } });
        expect(await probeHDRSupport(true)).toMatchObject({ hdr10: true, hlg: false, dolbyVision: false });
        expect(decodingInfo).toHaveBeenCalledTimes(2);
    });
    it("keeps unsupported or non-smooth HDR decoders on the SDR transcode path", async () => {
        vi.spyOn(window, "matchMedia").mockReturnValue({ matches: true } as MediaQueryList);
        vi.stubGlobal("MediaSource", { isTypeSupported: () => true });
        vi.stubGlobal("navigator", {
            mediaCapabilities: { decodingInfo: async () => ({ supported: true, smooth: false }) },
        });
        expect(await probeHDRSupport(true)).toMatchObject({ hdr10: false, hlg: false });
    });
});

it("rejects HEVC profiles that the decoder cannot play smoothly", async () => {
    vi.stubGlobal("MediaSource", { isTypeSupported: () => true });
    vi.stubGlobal("navigator", {
        mediaCapabilities: { decodingInfo: async () => ({ supported: true, smooth: false }) },
    });
    expect(await probeHevcPlayback()).toEqual({ main: false, main10: false });
});

it("does not advertise MSE-only HEVC for native MP4 files", async () => {
    vi.spyOn(HTMLMediaElement.prototype, "canPlayType").mockImplementation((type) =>
        type.includes("avc1") || type.includes("mp4a") ? "probably" : "",
    );
    vi.stubGlobal("MediaSource", { isTypeSupported: () => true });
    const profile = await buildDeviceProfile();
    expect(profile.DirectPlayProfiles.some((p) => p.VideoCodec?.includes("hevc"))).toBe(false);
    expect(profile.HlsProfiles?.some((p) => p.VideoCodec?.includes("hevc"))).toBe(true);
});

describe("source-specific decoder limits", () => {
    const track = {
        id: 1,
        media_file_id: 90,
        stream_index: 0,
        is_default: true,
        codec: "hevc",
        profile: "Main 10",
        level: "150",
        bit_depth: 10,
        width: 3840,
        height: 2160,
        fps: 23.976,
        color_transfer: "smpte2084",
    };
    function setup(support: (config: MediaDecodingConfiguration) => boolean) {
        vi.spyOn(window, "matchMedia").mockReturnValue({ matches: false } as MediaQueryList);
        vi.stubGlobal("screen", { width: 2560, height: 1440 });
        vi.stubGlobal("MediaSource", { isTypeSupported: () => true });
        const decodingInfo = vi.fn(async (config: MediaDecodingConfiguration) => ({
            supported: true,
            smooth: support(config),
        }));
        vi.stubGlobal("navigator", { userAgent: "Chrome", mediaCapabilities: { decodingInfo } });
        return decodingInfo;
    }

    it("allows HEVC HDR10 remux on an SDR screen when the actual stream decodes smoothly", async () => {
        const probe = setup(({ video }) => video?.transferFunction !== "hlg");
        const { profile, allowVideoStreamCopy } = await buildPlaybackProfile(track, 25400000);
        expect(allowVideoStreamCopy).toBe(true);
        expect(probe).toHaveBeenCalledWith({
            type: "media-source",
            video: {
                contentType: 'video/mp4; codecs="hvc1.2.4.L150.B0"',
                width: 3840,
                height: 2160,
                framerate: 23.976,
                bitrate: 25400000,
                transferFunction: "pq",
                colorGamut: "rec2020",
            },
        });
        expect(profile.HlsProfiles?.some((p) => p.VideoCodec?.includes("hevc"))).toBe(true);
        const conditions = profile.CodecProfiles.filter((p) => p.Codec === "hevc").flatMap((p) => p.Conditions);
        expect(Object.fromEntries(conditions.map((c) => [c.Property, c.Value]))).toMatchObject({
            Width: "3840",
            Height: "2160",
            VideoRangeType: "SDR|HDR10",
            VideoBitDepth: "10",
        });
    });

    it("does not infer HDR from smooth SDR Main 10 playback", async () => {
        setup(({ video }) => !video?.transferFunction);
        const { profile, allowVideoStreamCopy } = await buildPlaybackProfile(track);
        expect(allowVideoStreamCopy).toBe(true);
        expect(profile.CodecProfiles.filter((p) => p.Codec === "hevc").flatMap((p) => p.Conditions)).toContainEqual(
            expect.objectContaining({ Property: "VideoRangeType", Value: "SDR" }),
        );
    });

    it("allows native HEVC even when the browser rejects 4K", async () => {
        setup(({ video }) => video?.width === 1920);
        vi.stubGlobal("ferelixDesktop", { info: async () => ({ platform: "linux", capabilities: ["hevc", "dts"] }) });
        const result = await buildPlaybackProfile(track);
        expect(result.allowVideoStreamCopy).toBe(true);
        expect(result.profile.DirectPlayProfiles[0].VideoCodec).toContain("hevc");
        expect(result.profile.HlsProfiles.some((p) => p.VideoCodec?.includes("hevc"))).toBe(false);
    });

    it("does not reuse a 1080p result for an unsupported 4K source", async () => {
        setup(({ video }) => video?.width === 1920);
        const hd = await buildPlaybackProfile({ ...track, width: 1920, height: 1080, level: "120" });
        const uhd = await buildPlaybackProfile(track);
        expect(hd.allowVideoStreamCopy).toBe(true);
        expect(uhd.allowVideoStreamCopy).toBe(false);
        expect(uhd.profile.TranscodingProfiles.some((p) => p.VideoCodec?.includes("h264"))).toBe(true);
    });

    it("retains the H.264 output when the source itself is too demanding", async () => {
        setup(({ video }) => video?.width === 1920);
        const result = await buildPlaybackProfile({
            ...track,
            codec: "h264",
            bit_depth: 8,
            profile: "High",
            level: "51",
            color_transfer: "bt709",
        });
        expect(result.allowVideoStreamCopy).toBe(false);
        expect(result.profile.HlsProfiles?.some((p) => p.VideoCodec?.includes("h264"))).toBe(true);
    });

    it("does not cap H.264 at a bitrate derived from the display", async () => {
        const probe = setup(() => true);
        const { profile, allowVideoStreamCopy } = await buildPlaybackProfile({
            ...track,
            codec: "h264",
            bit_depth: 8,
            profile: "High",
            level: "51",
            bitrate: 41000000,
            color_transfer: "bt709",
        });
        expect(allowVideoStreamCopy).toBe(true);
        expect(probe).toHaveBeenCalledWith(
            expect.objectContaining({
                video: expect.objectContaining({ contentType: 'video/mp4; codecs="avc1.640033"', bitrate: 41000000 }),
            }),
        );
        const conditions = profile.CodecProfiles.filter((p) => p.Codec === "h264").flatMap((p) => p.Conditions);
        expect(conditions.some((c) => c.Property === "VideoBitrate")).toBe(false);
        expect(conditions).toContainEqual(expect.objectContaining({ Property: "Width", Value: "3840" }));
    });
});
