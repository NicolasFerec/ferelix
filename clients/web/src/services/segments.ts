import type { components } from "../api/types";

type Schema = components["schemas"];

export function segmentAt(
    segments: Schema["MediaSegment"][],
    prefs: Schema["SkipPreferences"] | undefined,
    time: number,
    duration: number,
    consumed: Set<string>,
    paused: boolean,
) {
    const part = segments.find((s) => time * 1000 >= s.start_ms && time * 1000 < s.end_ms && prefs?.[s.kind] !== "off");
    if (!part) return;
    const key = part.kind + ":" + part.start_ms;
    const end = part.end_ms / 1000;
    const landing = duration ? Math.min(duration - 5.5, end) : end;
    const automatic =
        !!part.automatic && prefs?.[part.kind] === "auto" && !paused && !consumed.has(key) && landing > time;
    return { key, end, kind: part.kind, to: automatic ? landing : end, automatic };
}
