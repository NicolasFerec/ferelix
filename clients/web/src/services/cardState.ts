import type { ItemCard, MediaCardInfo } from "@/api/client";

export function continueWatching(active: ItemCard[], next: ItemCard[]) {
    const series = new Set(active.map((card) => card.series_id).filter((id) => id != null));
    return [...active, ...next.filter((card) => card.kind === "episode" && !series.has(card.series_id))];
}

export function remainingMinutes(card: ItemCard) {
    if (!card.resume_active) return 0;
    const seconds = card.remaining_seconds ?? (card.duration_seconds ?? 0) - (card.position_seconds ?? 0);
    return Math.max(0, Math.ceil(seconds / 60));
}

export function fileResumePosition(file?: MediaCardInfo | null) {
    const view = file?.user_view;
    if (!view) return 0;
    if (view.resume_active != null) return view.resume_active ? Math.max(0, view.position_seconds) : 0;
    // Legacy servers didn't distinguish a completed play from a rewatch.
    const duration = view.duration_seconds || file.duration;
    return !view.watched && duration && view.position_seconds >= 10 && view.position_seconds < duration - 10
        ? view.position_seconds
        : 0;
}

export function fileProgress(file?: MediaCardInfo | null) {
    if (file?.progress_percent != null) return file.progress_percent;
    const duration = file?.user_view?.duration_seconds || file?.duration;
    return duration && duration > 0 ? Math.min(100, (100 * fileResumePosition(file)) / duration) : 0;
}
