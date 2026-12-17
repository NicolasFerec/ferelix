import type { AudioTrackOption, SubtitleTrackOption } from "./playerUi";

function parseTag(code?: string | null) {
    if (!code) return;
    try {
        const tag = new Intl.Locale(code.replaceAll("_", "-"));
        if (tag.language && !["und", "mul", "zxx", "mis"].includes(tag.language)) return tag;
    } catch {
        // Container tags can contain arbitrary strings.
    }
}

function region(language?: string | null, raw?: string | null, title?: string | null) {
    const tag = parseTag(language);
    if (!tag) return;
    if (tag.language === "fr") {
        const france = /\b(?:VFF|TrueFrench)\b/i.test(title ?? "");
        const canada = /\b(?:VFQ|Québec|Quebec)\b/i.test(title ?? "");
        if (france && canada) return;
        if (france) return "FR";
        if (canada) return "CA";
    }
    const original = parseTag(raw);
    if (tag.region) return tag.region;
    if (original?.language === tag.language && original.region) return original.region;
    if (tag.language === "fr" && /\bVFI\b/i.test(title ?? "")) return;
    return tag.language === "en" ? "GB" : tag.maximize().region;
}

export function audioFlag(track: AudioTrackOption) {
    return region(
        track.effective_language === undefined ? track.language : track.effective_language,
        track.language,
        track.title,
    );
}

export function subtitleFlag(track: SubtitleTrackOption) {
    return region(track.presentation ? track.presentation.language : track.language, track.language, track.title);
}
