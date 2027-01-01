import type { Schema } from "./media";
export type Item = Schema["ItemCardSchema"];
export type Card = Item | Schema["MediaCardSchema"];
export type External = {
    kind: "movie" | "series" | "person";
    id: number;
    title: string;
    poster?: string | null;
    year?: number | null;
    roles?: string[];
};
export type Row = { name: string; items: Card[]; browse?: Schema["HomepageRow"]; saved?: boolean };
export function libraryQuery(id: number, kind: string, row?: Schema["HomepageRow"]) {
    const params = new URLSearchParams({ library_id: String(id), kind });
    if (row && !row.browse) params.set("row_id", String(row.playlist_id));
    else if (kind !== "collection") params.set("available_titles", "true");
    for (const [key, value] of Object.entries(row?.browse?.catalogue ?? {})) {
        if (value == null) continue;
        if (Array.isArray(value)) {
            for (const entry of value) params.append(key, String(entry));
        } else params.set(key, typeof value === "object" ? JSON.stringify(value) : String(value));
    }
    params.set("sort", row?.browse?.sort ?? (row ? "row" : "title"));
    params.set("seed", String(row?.shuffle_seed ?? Math.floor(Math.random() * 4294967296)));
    return params.toString();
}
export function letters(counts: Record<string, number>, reverse: boolean) {
    const keys = Array.from("#ABCDEFGHIJKLMNOPQRSTUVWXYZ");
    let offset = 0;
    return (reverse ? keys.reverse() : keys)
        .filter((k) => counts[k] > 0)
        .map((k) => {
            const entry = { key: k, offset };
            offset += counts[k];
            return entry;
        });
}
export function workLink(work: Schema["Work"]): External | undefined {
    const [, kind, id] = work.key.split(":");
    if (!work.key.startsWith("tmdb:") || !(Number(id) > 0) || (kind !== "series" && kind !== "movie")) return;
    return { kind, id: Number(id), title: work.title, poster: work.poster, year: work.year, roles: work.roles ?? [] };
}

export function catalogueQuery(filter: string) {
    const query = new URLSearchParams(filter);
    const options: Record<string, unknown> = {};
    for (const [key, value] of query) {
        if (key === "advanced") options[key] = JSON.parse(value);
        else if (key === "genres" || query.getAll(key).length > 1) options[key] = query.getAll(key);
        else options[key] = value;
    }
    return options as Parameters<typeof import("../api/client").items.list>[0];
}
