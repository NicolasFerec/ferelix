import { type ItemCard, items, reader, type WatchlistSort, watchlist } from "@/api/client";

export function loadDetail(id: number, episode: number | undefined, signal: AbortSignal) {
    return episode == null ? items.get(id, signal) : items.seasonEpisode(id, episode, signal);
}
export function loadSeasonsPage(parent_id: number, skip: number, size: number, signal: AbortSignal) {
    return items.list({ parent_id, kind: "season", skip, limit: size + 1 }, signal);
}
export function childrenQuery(item: ItemCard | null, parent?: number | null) {
    return item?.kind === "collection"
        ? { collection_id: item.id }
        : { parent_id: parent ?? undefined, kind: "episode" as const };
}
export function loadSaved(page: number, sort: WatchlistSort, signal: AbortSignal) {
    return watchlist.page(page * 48, 48, sort, signal);
}
export function localSearch(q: string, skip: number, size: number, signal: AbortSignal) {
    return items.list({ q, available_titles: true, skip, limit: size + 1 }, signal);
}
export function appendUnique<T>(current: T[] = [], incoming: T[] = [], identify: (item: T) => string | number) {
    const values = new Map(current.map((item) => [identify(item), item]));
    for (const item of incoming) values.set(identify(item), item);
    return [...values.values()];
}
type Hits = Awaited<ReturnType<typeof reader.discover>>["results"];
export async function remoteSearch(q: string, language: string, page: number, signal: AbortSignal, previous?: Hits) {
    const data = await reader.discover(q, language, page, signal);
    return { ...data, results: appendUnique(previous ?? [], data.results ?? [], (hit) => hit.kind + hit.id) };
}

// A resume target can be in a season outside the first page. Verify its parent
// before including that season in the current series.
export async function resolveSeason(
    parent: number,
    seasons: ItemCard[],
    requested: number | undefined,
    episode: ItemCard | null | undefined,
    signal: AbortSignal,
) {
    const current = episode?.kind === "episode" ? episode : undefined;
    for (const id of new Set([requested, current?.parent_id])) {
        if (!id || id === parent || !Number.isInteger(id) || id < 1) continue;
        const known = seasons.find((season) => season.id === id);
        if (known) return known;
        const result = await items.get(id, signal).catch(() => null);
        signal.throwIfAborted();
        if (result?.kind === "season" && result.parent_id === parent) return result;
    }
    const numbered =
        current?.season_number != null ? seasons.find((s) => s.season_number === current.season_number) : undefined;
    return numbered ?? seasons.find((s) => (s.season_number || 0) > 0) ?? seasons[0];
}
