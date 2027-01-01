import { type FollowTarget, watchlist } from "@/api/client";
import { notifyWatchlistChange } from "@/composables/useWatchlistArrivals";

export async function setSaved(
    destination: { target?: FollowTarget; mediaId?: number | null },
    saved: boolean,
    language: string,
) {
    if (destination.target) {
        const { kind, tmdb_id } = destination.target;
        const confirmed = await watchlist.follow({ kind, tmdb_id }, language, saved);
        notifyWatchlistChange();
        return confirmed;
    }
    if (!destination.mediaId) return;
    const result = await (saved ? watchlist.add : watchlist.remove)(destination.mediaId);
    return result.in_watchlist;
}
