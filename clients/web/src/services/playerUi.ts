import type { components } from "@/api/types";

export interface AudioTrackOption {
    technologies?: string[];
    id: number;
    stream_index: number;
    codec?: string;
    language?: string | null;
    effective_language?: string | null;
    display_title?: string | null;
    channels?: number | null;
    bitrate?: number | null;
    sample_rate?: number | null;
    title?: string | null;
    is_default?: boolean;
}

export interface SubtitleTrackOption {
    id: number;
    stream_index: number;
    codec: string;
    language?: string;
    title?: string;
    presentation?: components["schemas"]["SubtitleInfo"] | null;
    is_forced: boolean;
    is_default: boolean;
}

export interface ResolutionOption {
    width: number;
    height: number;
    label: string;
    is_original: boolean;
}

export function reducedVideoSize(
    video: HTMLVideoElement,
    source?: { width?: number | null; height?: number | null } | null,
) {
    const { videoWidth: width, videoHeight: height } = video;
    if (!width || !height || !source?.width || !source.height) return;
    if (width < source.width || height < source.height) return `${width}x${height}`;
}

export function resolutionLabel(option: ResolutionOption, original: string): string {
    return option.is_original ? `${original} (${option.width}x${option.height})` : option.label;
}

export interface BufferedPercentage {
    start: number;
    width: number;
}

export type PlaybackMethod = "DirectPlay" | "DirectStream" | "Transcode";

export function formatTime(seconds: number): string {
    if (!seconds || Number.isNaN(seconds)) {
        return "0:00";
    }

    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const secs = Math.floor(seconds % 60);

    if (hours > 0) {
        return `${hours}:${minutes.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
    }

    return `${minutes}:${secs.toString().padStart(2, "0")}`;
}

function languageName(code: string | null | undefined, locale: string): string {
    if (!code) return "";
    try {
        const name = new Intl.DisplayNames([locale], {
            type: "language",
            languageDisplay: "standard",
            fallback: "none",
        }).of(code);
        if (name) return name.charAt(0).toLocaleUpperCase(locale) + name.slice(1);
    } catch {
        // A container can store arbitrary text instead of a valid language code.
    }
    return code.toUpperCase();
}

export function audioLanguage(track: AudioTrackOption) {
    return track.effective_language === undefined ? track.language : track.effective_language;
}

export function getAudioTrackLabel(track: AudioTrackOption, locale: string, fallback: string): string {
    const language = languageName(audioLanguage(track), locale);
    const codec = track.codec?.toUpperCase();
    const layout = track.channels ? formatChannelCount(track.channels) : "";
    const title = track.display_title === undefined ? track.title : track.display_title;
    const tokens = (title ?? "").split(/\s+/).filter((token) => {
        const value = token.replace(/^[([]+|[)\]]+$/g, "").toUpperCase();
        if (codec && value.replaceAll("-", "") === codec.replaceAll("-", "")) return false;
        if (layout && value === layout) return false;
        if (layout === "2.0" && ["STEREO", "STÉRÉO"].includes(value)) return false;
        return !(layout === "1.0" && value === "MONO");
    });
    const extra = tokens.join(" ").replace(/^[\s·|–-]+|[\s·|–-]+$/g, "");
    const variant = extra.match(/^\(?(VFF|VFQ|VFI|TRUEFRENCH)\)?$/i);
    const label =
        language && variant
            ? `${language} (${variant[1].toUpperCase()})`
            : [language, extra].filter(Boolean).join(" · ");
    const parts = [label, [codec, layout].filter(Boolean).join(" ")];
    const number = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 });
    if (track.bitrate && track.bitrate > 0) {
        parts.push(
            track.bitrate >= 1_000_000
                ? `${number.format(track.bitrate / 1_000_000)} Mbps`
                : `${number.format(Math.round(track.bitrate / 1000))} Kbps`,
        );
    }
    if (track.sample_rate && track.sample_rate > 0) parts.push(`${number.format(track.sample_rate / 1000)} kHz`);
    return parts.filter(Boolean).join(" · ") || fallback;
}

const subtitleFormats: Record<string, string> = {
    subrip: "SRT",
    webvtt: "WebVTT",
    mov_text: "TX3G",
    hdmv_pgs_subtitle: "PGS",
    pgssub: "PGS",
    dvd_subtitle: "VobSub",
    dvdsub: "VobSub",
    vobsub: "VobSub",
    dvb_subtitle: "DVB",
};

export function getSubtitleTrackLabel(track: SubtitleTrackOption, locale: string, t: (key: string) => string): string {
    const info = track.presentation;
    const language = languageName(info ? info.language : track.language, locale);
    const parts = [language || t("mediaDetail.track.unknown")];
    if (info?.forced ?? track.is_forced) parts.push(t("mediaDetail.track.forced"));
    else if (info?.full) parts.push(t("mediaDetail.track.full"));
    if (info?.sdh) parts.push("SDH");
    if (info?.commentary) parts.push(t("mediaDetail.track.commentary"));
    const extra = info ? info.extra : track.title;
    if (extra) parts.push(extra);
    if (track.codec) parts.push(subtitleFormats[track.codec.toLowerCase()] ?? track.codec.toUpperCase());
    return parts.join(" · ");
}

function formatChannelCount(channels: number): string {
    if (channels === 1 || channels === 2) {
        return `${channels}.0`;
    }
    if (channels === 6) {
        return "5.1";
    }
    if (channels === 8) {
        return "7.1";
    }

    return `${channels}ch`;
}
