import type { MediaFile } from "@/api/client";

/**
 * Device Profile Builder
 *
 * Probes browser capabilities and builds a Jellyfin-compatible device profile
 * that describes what codecs, containers, and quality levels the client supports.
 */

interface CodecSupport {
    video: Record<string, string[]>;
    audio: Record<string, string[]>;
}

export interface HDRSupport {
    hdr10: boolean;
    dolbyVision: boolean;
    hlg: boolean;
    bitDepth10: boolean;
    bitDepth12: boolean;
    wideColorGamut: boolean;
    mediaCapabilitiesApi?: boolean;
}

interface DisplayCapabilities {
    maxWidth: number;
    maxHeight: number;
    devicePixelRatio: number;
}

export interface DirectPlayProfile {
    Type: "Video" | "Audio";
    Container: string;
    VideoCodec?: string;
    AudioCodec?: string;
}

interface ProfileCondition {
    Condition: string;
    Property: string;
    Value: string;
    IsRequired: boolean;
}

interface CodecProfile {
    Type: "Video" | "Audio";
    Codec?: string;
    Conditions: ProfileCondition[];
}

interface TranscodingProfile {
    Type: "Video" | "Audio";
    Container: string;
    VideoCodec?: string;
    AudioCodec?: string;
    Protocol: string;
    EstimateContentLength: boolean;
    EnableMpegtsM2TsMode: boolean;
    TranscodeSeekInfo: string;
    CopyTimestamps: boolean;
    Context: string;
    EnableSubtitlesInManifest?: boolean;
    MaxAudioChannels?: string;
}

interface SubtitleProfile {
    Format: string;
    Method: string;
}

interface DeviceIdentification {
    FriendlyName: string;
    Manufacturer: string;
    ModelName: string;
    ModelDescription: string;
    ModelNumber: string;
    SerialNumber: string;
    ModelUrl: string;
}

interface DebugInfo {
    userAgent: string;
    codecSupport: CodecSupport;
    hdrSupport: HDRSupport;
    displayCaps: DisplayCapabilities;
    timestamp: string;
}

export interface DeviceProfile {
    Name: string;
    Id: string;
    Identification: DeviceIdentification;
    DirectPlayProfiles: DirectPlayProfile[];
    HlsProfiles?: DirectPlayProfile[];
    CodecProfiles: CodecProfile[];
    TranscodingProfiles: TranscodingProfile[];
    SubtitleProfiles: SubtitleProfile[];
    _DebugInfo: DebugInfo;
}

/**
 * Probe browser codec support using HTML5 video element canPlayType()
 */
function probeCodecSupport(): CodecSupport {
    const video = document.createElement("video");
    const audio = document.createElement("audio");

    const support: CodecSupport = {
        video: {},
        audio: {},
    };

    // Helper function to normalize canPlayType results
    const canPlay = (result: string): boolean => {
        return result === "probably" || result === "maybe";
    };

    // Test video containers and codecs
    const videoTests = [
        // MP4 container and variants
        { container: "mp4", codec: "h264", mime: 'video/mp4; codecs="avc1.42E01E"' }, // H.264 Baseline
        { container: "mp4", codec: "h264", mime: 'video/mp4; codecs="avc1.4D401F"' }, // H.264 Main
        { container: "mp4", codec: "h264", mime: 'video/mp4; codecs="avc1.64001F"' }, // H.264 High
        { container: "mp4", codec: "h264", mime: 'video/mp4; codecs="avc1.640028"' }, // H.264 High L4.0
        { container: "mp4", codec: "h264", mime: 'video/mp4; codecs="avc1.640032"' }, // H.264 High L5.0
        { container: "mp4", codec: "hevc", mime: 'video/mp4; codecs="hvc1.1.6.L93.90"' }, // HEVC Main
        { container: "mp4", codec: "hevc", mime: 'video/mp4; codecs="hev1.1.6.L93.90"' }, // HEVC Main (hev1)
        { container: "mp4", codec: "av1", mime: 'video/mp4; codecs="av01.0.04M.08"' }, // AV1
        { container: "mp4", codec: "vp9", mime: 'video/mp4; codecs="vp09.00.10.08"' }, // VP9

        // M4V (iTunes/Apple variant of MP4)
        { container: "m4v", codec: "h264", mime: 'video/mp4; codecs="avc1.42E01E"' },
        { container: "m4v", codec: "h264", mime: 'video/mp4; codecs="avc1.64001F"' },

        // MOV (QuickTime) - browsers treat as MP4
        { container: "mov", codec: "h264", mime: 'video/mp4; codecs="avc1.42E01E"' },
        { container: "mov", codec: "h264", mime: 'video/mp4; codecs="avc1.64001F"' },
        { container: "mov", codec: "hevc", mime: 'video/mp4; codecs="hvc1.1.6.L93.90"' },

        // WebM container
        { container: "webm", codec: "vp8", mime: 'video/webm; codecs="vp8"' },
        { container: "webm", codec: "vp9", mime: 'video/webm; codecs="vp9"' },
        { container: "webm", codec: "vp9", mime: 'video/webm; codecs="vp09.00.10.08"' }, // VP9 Profile 0
        { container: "webm", codec: "av1", mime: 'video/webm; codecs="av01.0.04M.08"' }, // AV1

        // Matroska container (MKV) - limited browser support
        { container: "mkv", codec: "h264", mime: 'video/x-matroska; codecs="avc1.42E01E"' },
        { container: "mkv", codec: "hevc", mime: 'video/x-matroska; codecs="hvc1.1.6.L93.90"' },
    ];

    // Test audio codecs
    const audioTests = [
        // MP4 container and variants
        { container: "mp4", codec: "aac", mime: 'audio/mp4; codecs="mp4a.40.2"' }, // AAC-LC
        { container: "mp4", codec: "aac", mime: 'audio/mp4; codecs="mp4a.40.5"' }, // HE-AAC
        { container: "mp4", codec: "ac3", mime: 'audio/mp4; codecs="ac-3"' }, // AC-3
        { container: "mp4", codec: "eac3", mime: 'audio/mp4; codecs="ec-3"' }, // E-AC-3

        // M4V container (treat as MP4 for audio)
        { container: "m4v", codec: "aac", mime: 'audio/mp4; codecs="mp4a.40.2"' },

        // MOV container (treat as MP4 for audio)
        { container: "mov", codec: "aac", mime: 'audio/mp4; codecs="mp4a.40.2"' },
        { container: "mov", codec: "ac3", mime: 'audio/mp4; codecs="ac-3"' },

        // WebM container
        { container: "webm", codec: "opus", mime: 'audio/webm; codecs="opus"' },
        { container: "webm", codec: "vorbis", mime: 'audio/webm; codecs="vorbis"' },

        // Other formats
        { container: "mp3", codec: "mp3", mime: "audio/mpeg" },
        { container: "flac", codec: "flac", mime: "audio/flac" },
        { container: "ogg", codec: "vorbis", mime: 'audio/ogg; codecs="vorbis"' },
    ];

    // Test video codec support
    support.video = {};
    videoTests.forEach((test) => {
        const result = video.canPlayType(test.mime);
        if (canPlay(result)) {
            if (!support.video[test.container]) support.video[test.container] = [];
            if (!support.video[test.container].includes(test.codec)) {
                support.video[test.container].push(test.codec);
            }
        }
    });

    // Test audio codec support
    support.audio = {};
    audioTests.forEach((test) => {
        let result: string;
        // Use video element for container formats, audio element for standalone formats
        if (["mp4", "webm"].includes(test.container)) {
            result = video.canPlayType(test.mime);
        } else {
            result = audio.canPlayType(test.mime);
        }

        if (canPlay(result)) {
            if (!support.audio[test.container]) support.audio[test.container] = [];
            if (!support.audio[test.container].includes(test.codec)) {
                support.audio[test.container].push(test.codec);
            }
        }
    });

    return support;
}

type Track = NonNullable<MediaFile["video_tracks"]>[number];
type DecoderInput = Pick<Track, "width" | "height" | "bitrate" | "fps" | "level">;

export function hevcType(main10: boolean, input: DecoderInput) {
    const level = Number(input.level) || ((input.width ?? 3840) > 1920 || (input.height ?? 2160) > 1080 ? 150 : 120);
    return `video/mp4; codecs="hvc1.${main10 ? "2.4" : "1.6"}.L${level}.${main10 ? "B0" : "90"}"`;
}

// HDR input support is distinct from the output display's dynamic range.
export async function probeHDRSupport(main10: boolean, input: DecoderInput = {}): Promise<HDRSupport> {
    const wideColorGamut =
        window.matchMedia("(color-gamut: p3)").matches || window.matchMedia("(color-gamut: rec2020)").matches;
    const [hdr10, hlg] = main10
        ? await Promise.all([
              probeVideoDecoder(hevcType(true, input), input, "pq"),
              probeVideoDecoder(hevcType(true, input), input, "hlg"),
          ])
        : [false, false];
    return {
        hdr10,
        hlg,
        dolbyVision: false,
        bitDepth10: main10,
        bitDepth12: false,
        wideColorGamut,
        mediaCapabilitiesApi: !!navigator.mediaCapabilities?.decodingInfo,
    };
}

async function probeVideoDecoder(
    contentType: string,
    input: DecoderInput = {},
    transferFunction?: "pq" | "hlg",
): Promise<boolean> {
    const video = document.createElement("video");
    const mse = typeof MediaSource !== "undefined" && MediaSource.isTypeSupported(contentType);
    if (!mse && !(video.canPlayType("application/vnd.apple.mpegurl") && video.canPlayType(contentType))) return false;
    return (
        (await smoothDecoding({
            type: mse ? "media-source" : "file",
            video: {
                contentType,
                width: input.width || 3840,
                height: input.height || 2160,
                bitrate: input.bitrate || 20000000,
                framerate: input.fps || 24,
                ...(transferFunction ? { transferFunction, colorGamut: "rec2020" } : {}),
            },
        })) ?? false
    );
}

// Unknown is distinct from a measured rejection when another native decoder is available.
export async function smoothDecoding(config: MediaDecodingConfiguration): Promise<boolean | undefined> {
    if (!navigator.mediaCapabilities?.decodingInfo) return undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
        const answer = await Promise.race([
            navigator.mediaCapabilities.decodingInfo(config),
            new Promise<null>((resolve) => {
                timer = setTimeout(() => resolve(null), 1500);
            }),
        ]);
        return answer ? answer.supported && answer.smooth !== false : undefined;
    } catch {
        return undefined;
    } finally {
        clearTimeout(timer);
    }
}

/**
 * Display information for diagnostics only
 */
function probeDisplayCapabilities(): DisplayCapabilities {
    const screen: Screen = window.screen || ({} as Screen);

    return {
        maxWidth: screen.width || 1920,
        maxHeight: screen.height || 1080,
        devicePixelRatio: window.devicePixelRatio || 1,
    };
}

/**
 * Build DirectPlayProfiles - formats the client can play natively
 */
function buildDirectPlayProfiles(codecSupport: CodecSupport): DirectPlayProfile[] {
    const profiles: DirectPlayProfile[] = [];

    // Video profiles
    Object.entries(codecSupport.video).forEach(([container, videoCodecs]) => {
        // Find compatible audio codecs for this container
        const audioCodecs = codecSupport.audio[container] || [];

        if (videoCodecs.length > 0 && audioCodecs.length > 0) {
            profiles.push({
                Type: "Video",
                Container: container,
                VideoCodec: videoCodecs.join(","),
                AudioCodec: audioCodecs.join(","),
            });
        }
    });

    // Audio-only profiles
    Object.entries(codecSupport.audio).forEach(([container, audioCodecs]) => {
        if (audioCodecs.length > 0) {
            profiles.push({
                Type: "Audio",
                Container: container,
                AudioCodec: audioCodecs.join(","),
            });
        }
    });

    return profiles;
}

/**
 * Build CodecProfiles - constraints and limitations for specific codecs
 */
function videoLimits(level: number, input: DecoderInput, supported: boolean): ProfileCondition[] {
    const limits = {
        VideoLevel: supported ? Math.max(level, Number(input.level) || 0) : level,
        Width: supported ? input.width || 3840 : 1920,
        Height: supported ? input.height || 2160 : 1080,
    };
    return Object.entries(limits).map(([Property, limit]) => ({
        Condition: "LessThanEqual",
        Property,
        Value: String(limit),
        IsRequired: false,
    }));
}

function buildCodecProfiles(
    hdrSupport: HDRSupport,
    h264: ProfileCondition[],
    hevcConditions: ProfileCondition[],
): CodecProfile[] {
    const profiles: CodecProfile[] = [{ Type: "Video", Codec: "h264", Conditions: h264 }];

    // Safari HEVC quirks - only specific codec tags
    const isSafari = /^((?!chrome|android).)*safari/i.test(navigator.userAgent);
    if (isSafari) {
        hevcConditions.push({
            Condition: "EqualsAny",
            Property: "VideoCodecTag",
            Value: "hvc1|dvh1", // Only these tags work in Safari
            IsRequired: true,
        });
    }

    profiles.push({
        Type: "Video",
        Codec: "hevc",
        Conditions: hevcConditions,
    });

    const videoRanges = ["SDR", ...(hdrSupport.hdr10 ? ["HDR10"] : []), ...(hdrSupport.hlg ? ["HLG"] : [])];
    for (const codec of ["h264", "hevc", "vp9", "av1"]) {
        profiles.push({
            Type: "Video",
            Codec: codec,
            Conditions: [
                {
                    Condition: "EqualsAny",
                    Property: "VideoRangeType",
                    Value: codec === "hevc" ? videoRanges.join("|") : "SDR",
                    IsRequired: true,
                },
            ],
        });
    }
    profiles.push({
        Type: "Video",
        Codec: "h264",
        Conditions: [{ Condition: "LessThanEqual", Property: "VideoBitDepth", Value: "8", IsRequired: true }],
    });

    return profiles;
}

/**
 * Build TranscodingProfiles - fallback configurations when direct play fails
 */
function buildTranscodingProfiles(): TranscodingProfile[] {
    return [
        // Video transcoding fallback
        {
            Type: "Video",
            Container: "mp4",
            VideoCodec: "h264",
            AudioCodec: "aac",
            Protocol: "hls",
            EstimateContentLength: false,
            EnableMpegtsM2TsMode: false,
            TranscodeSeekInfo: "Auto",
            CopyTimestamps: false,
            Context: "Streaming",
            EnableSubtitlesInManifest: false,
            MaxAudioChannels: "8",
        },
        // Audio-only transcoding fallback
        {
            Type: "Audio",
            Container: "mp4",
            AudioCodec: "aac",
            Protocol: "hls",
            EstimateContentLength: false,
            EnableMpegtsM2TsMode: false,
            TranscodeSeekInfo: "Auto",
            CopyTimestamps: false,
            Context: "Streaming",
        },
    ];
}

/**
 * Build complete device profile
 */
export async function buildDeviceProfile(): Promise<DeviceProfile> {
    return (await buildPlaybackProfile()).profile;
}

// A failed source probe must not remove H.264/AAC as an HLS fallback target.
export async function buildPlaybackProfile(track?: Track, fileBitrate?: number | null) {
    const input: DecoderInput = {
        width: track?.width,
        height: track?.height,
        fps: track?.fps,
        bitrate: track?.bitrate || fileBitrate,
        level: track?.level,
    };
    const codec = track?.codec?.toLowerCase();
    const isHevc = codec === "hevc" || codec === "h265";
    const hevcInput = isHevc ? input : {};
    const h264Input = codec === "h264" ? input : {};
    const avcLevel = Number(h264Input.level) || ((h264Input.width ?? 3840) > 1920 ? 51 : 40);
    const avcProfile = codec === "h264" ? (track?.profile?.toLowerCase() ?? "") : "";
    const avcPrefix = avcProfile.includes("baseline") ? "42e0" : avcProfile === "main" ? "4d00" : "6400";
    const avcType = `video/mp4; codecs="avc1.${avcPrefix}${avcLevel.toString(16).padStart(2, "0")}"`;
    const codecSupport = probeCodecSupport();
    const [hevc, vp9Main10, av1Main10, avcSupported] = await Promise.all([
        probeHevcPlayback(hevcInput),
        probeVideoDecoder('video/mp4; codecs="vp09.02.50.10"', codec === "vp9" ? input : {}),
        probeVideoDecoder('video/mp4; codecs="av01.0.12M.10"', codec === "av1" ? input : {}),
        probeVideoDecoder(avcType, h264Input),
    ]);
    // HLS.js appends MP4 to MediaSource, even for TS input. A native file
    // declaration is insufficient here, and vice versa.
    const video = document.createElement("video");
    const nativeHls = !!video.canPlayType("application/vnd.apple.mpegurl");
    function accepts(mime: string) {
        return typeof MediaSource !== "undefined" && typeof MediaSource.isTypeSupported === "function"
            ? MediaSource.isTypeSupported(mime)
            : nativeHls && !!video.canPlayType(mime);
    }
    const hlsVideo = [
        ["h264", "avc1.640028"],
        ["vp9", "vp09.00.41.08"],
        ["av1", "av01.0.08M.08"],
    ]
        .filter(([, codec]) => accepts(`video/mp4; codecs="${codec}"`))
        .map(([codec]) => codec);
    const hlsAudio = [
        ["aac", "mp4a.40.2"],
        ["ac3", "ac-3"],
        ["eac3", "ec-3"],
        ["opus", "opus"],
    ]
        .filter(([, codec]) => accepts(`audio/mp4; codecs="${codec}"`))
        .map(([codec]) => codec);
    if (hevc.main || hevc.main10) hlsVideo.push("hevc");
    const hlsProfiles = buildDirectPlayProfiles({ video: { mp4: hlsVideo }, audio: { mp4: hlsAudio } }).filter(
        (profile) => profile.Type === "Video",
    );
    const hdrSupport = await probeHDRSupport(hevc.main10, hevcInput);
    const hevcSupported =
        isHevc && (track?.bit_depth === 10 || track?.profile?.includes("10")) ? hevc.main10 : hevc.main;
    const hasProbe = !!navigator.mediaCapabilities?.decodingInfo;
    const rejectCopy = hasProbe && ((isHevc && !hevcSupported) || (codec === "h264" && !avcSupported));
    const displayCaps = probeDisplayCapabilities();

    const profile: DeviceProfile = {
        Name: "Ferelix Web Client",
        Id: "ferelix-web",
        Identification: {
            FriendlyName: "Ferelix Web Client",
            Manufacturer: "Ferelix",
            ModelName: "Web Browser",
            ModelDescription: "Web Browser Device Profile",
            ModelNumber: "1.0",
            SerialNumber: "web-client",
            ModelUrl: window.location.origin,
        },

        // Core capability arrays
        DirectPlayProfiles: buildDirectPlayProfiles(codecSupport),
        HlsProfiles: hlsProfiles,
        CodecProfiles: buildCodecProfiles(
            hdrSupport,
            videoLimits(52, h264Input, avcSupported),
            videoLimits(153, hevcInput, hasProbe && hevcSupported),
        ),
        TranscodingProfiles: buildTranscodingProfiles(),

        // Subtitle profiles
        SubtitleProfiles: [
            {
                Format: "vtt",
                Method: "External",
            },
            {
                Format: "srt",
                Method: "External",
            },
        ],

        // Metadata for debugging
        _DebugInfo: {
            userAgent: navigator.userAgent,
            codecSupport,
            hdrSupport,
            displayCaps,
            timestamp: new Date().toISOString(),
        },
    };

    for (const [codec, supports10Bit] of [
        ["hevc", hevc.main10],
        ["vp9", vp9Main10],
        ["av1", av1Main10],
    ] as const) {
        profile.CodecProfiles.push({
            Type: "Video",
            Codec: codec,
            Conditions: [
                {
                    Condition: "LessThanEqual",
                    Property: "VideoBitDepth",
                    Value: supports10Bit ? "10" : "8",
                    IsRequired: true,
                },
            ],
        });
    }
    if (window.ferelixDesktop) {
        const { capabilities, platform } = await window.ferelixDesktop.info();
        const { nativeProfile } = await import("./desktop");
        return {
            profile: nativeProfile(profile, capabilities, platform),
            allowVideoStreamCopy: capabilities.includes(codec ?? "") || !rejectCopy,
        };
    }
    return { profile, allowVideoStreamCopy: !rejectCopy };
}

/** Verify HEVC profiles on the actual browser HLS playback path. */
export async function probeHevcPlayback(input: DecoderInput = {}): Promise<{ main: boolean; main10: boolean }> {
    async function supported(main10: boolean) {
        // The server explicitly tags copied HEVC as hvc1, never hev1.
        const contentType = hevcType(main10, input);
        if (!navigator.mediaCapabilities?.decodingInfo) {
            const video = document.createElement("video");
            return (
                (typeof MediaSource !== "undefined" && MediaSource.isTypeSupported(contentType)) ||
                !!(video.canPlayType("application/vnd.apple.mpegurl") && video.canPlayType(contentType))
            );
        }
        return probeVideoDecoder(contentType, input);
    }
    const [main, main10] = await Promise.all([supported(false), supported(true)]);
    return { main, main10 };
}
