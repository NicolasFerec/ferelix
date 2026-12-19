import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import type { CatalogueFilters, HomepageRow, LibrarySort } from "@/api/client";
import { parseGroup } from "@/services/catalogueRules";

export function hasSortCaption(sort: LibrarySort) {
    return ![
        "title",
        "title_desc",
        "random",
        "row",
        "row_reverse",
        "duration",
        "duration_asc",
        "score",
        "score_asc",
    ].includes(sort);
}

export function newSeed() {
    return crypto.getRandomValues(new Uint32Array(1))[0];
}

function numberInRange(value: unknown, min: number, max: number) {
    if (typeof value !== "string" || !/^\d+$/.test(value)) return;
    const number = Number(value);
    return number >= min && number <= max ? number : undefined;
}

function filterQuery(filters: CatalogueFilters | NonNullable<HomepageRow["browse"]>["catalogue"]) {
    return {
        page: undefined,
        row: "row_id" in filters ? (filters.row_id ?? undefined) : undefined,
        available: filters.available_titles ? "true" : undefined,
        rules: filters.advanced ? JSON.stringify(filters.advanced) : undefined,
        genre: filters.genres?.length ? filters.genres : undefined,
        preset: filters.preset ?? undefined,
        technology: filters.technology ?? undefined,
        actor: filters.actor ?? undefined,
        director: filters.director ?? undefined,
        from: filters.year_from ?? undefined,
        to: filters.year_to ?? undefined,
        score: filters.min_score ?? undefined,
        watched: filters.watched?.toString(),
    };
}

export function rowDestination(row: HomepageRow) {
    return {
        path: `/library/${row.library_id}`,
        query: {
            tab: "library",
            ...filterQuery(row.browse?.catalogue ?? { row_id: row.playlist_id }),
            sort: row.browse?.sort ?? "row",
            seed: row.shuffle_seed ?? undefined,
        },
    };
}

export function useCatalogueFilters() {
    const route = useRoute();
    const router = useRouter();
    return computed<CatalogueFilters>({
        get(previous) {
            const query = route.query;
            const result: CatalogueFilters = {};
            const row = numberInRange(query.row, 1, Number.MAX_SAFE_INTEGER);
            if (row) result.row_id = row;
            if (query.available === "true") result.available_titles = true;
            const advanced = parseGroup(query.rules);
            if (advanced) result.advanced = advanced;
            const genres = [query.genre].flat().filter((g): g is string => !!g && g.length <= 150);
            if (genres.length) result.genres = [...new Set(genres)].slice(0, 30);
            if (query.preset === "duplicates" || query.preset === "unmatched") result.preset = query.preset;
            for (const role of ["actor", "director"] as const) {
                const name = query[role];
                if (typeof name === "string" && name && name.length <= 250) result[role] = name;
            }
            if (typeof query.technology === "string" && query.technology && query.technology.length <= 64)
                result.technology = query.technology;
            const from = numberInRange(query.from, 1, 9999);
            const to = numberInRange(query.to, from ?? 1, 9999);
            const score = numberInRange(query.score, 0, 100);
            if (from) result.year_from = from;
            if (to) result.year_to = to;
            if (score !== undefined) result.min_score = score;
            if (query.watched === "true" || query.watched === "false") result.watched = query.watched === "true";
            // Avoid reloading the alphabet on page-only changes.
            return previous && JSON.stringify(previous) === JSON.stringify(result) ? previous : result;
        },
        set(filters) {
            void router.replace({
                query: {
                    ...route.query,
                    ...filterQuery(filters),
                    available: route.query.available === "true" ? "true" : undefined,
                    sort:
                        !filters.row_id && ["row", "row_reverse"].includes(String(route.query.sort))
                            ? undefined
                            : route.query.sort,
                },
            });
        },
    });
}

type SortOption = { label: string; forward: LibrarySort; reverse: LibrarySort; desc: LibrarySort };

export const sorts: readonly SortOption[] = [
    { label: "library.sortTitle", forward: "title", reverse: "title_desc", desc: "title_desc" },
    { label: "library.sortAdded", forward: "added", reverse: "added_asc", desc: "added" },
    { label: "library.sortResolution", forward: "resolution", reverse: "resolution_asc", desc: "resolution" },
    { label: "library.sortDuration", forward: "duration", reverse: "duration_asc", desc: "duration" },
    { label: "library.sortScore", forward: "score", reverse: "score_asc", desc: "score" },
    { label: "library.sortBitrate", forward: "bitrate", reverse: "bitrate_asc", desc: "bitrate" },
    { label: "library.sortRelease", forward: "release", reverse: "release_asc", desc: "release" },
    { label: "library.sortRandom", forward: "random", reverse: "random", desc: "random" },
];

export const collectionSorts: readonly SortOption[] = [
    ...sorts.filter((option) => ["title", "added", "random"].includes(option.forward)),
    { label: "library.sortCount", forward: "count", reverse: "count_asc", desc: "count" },
    { label: "library.sortLatestAdded", forward: "latest_added", reverse: "latest_added_asc", desc: "latest_added" },
    {
        label: "library.sortLatestRelease",
        forward: "latest_release",
        reverse: "latest_release_asc",
        desc: "latest_release",
    },
    { label: "library.sortProgress", forward: "progress", reverse: "progress_asc", desc: "progress" },
];

export const legacyRowSorts: readonly SortOption[] = [
    { label: "library.sortRow", forward: "row", reverse: "row_reverse", desc: "row_reverse" },
    ...sorts,
];
