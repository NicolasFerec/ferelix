import type { MetadataItem, metadata } from "@/api/client";

export function associationLabel(item: { provider_ids?: Record<string, string>; metadata_status?: string } | null) {
    return item?.metadata_status === "needs_identification" ||
        (item?.provider_ids && !Object.keys(item.provider_ids).length)
        ? "metadata.associate"
        : "metadata.correctAssociation";
}

function normalize(name: string) {
    return name
        .normalize("NFKC")
        .toLowerCase()
        .replace(/[^\p{L}\p{N}]+/gu, " ")
        .trim();
}

type Matches = Awaited<ReturnType<typeof metadata.search>>;

export function rankSuggestions(results: Matches, query: string, item: MetadataItem): Matches {
    const title = normalize(query);
    const discovery = item.provider_data?.discovery as { year?: number } | undefined;
    const year = discovery?.year ?? Number(item.release_date?.slice(0, 4));
    function score(row: Matches[number]) {
        const titles = [row.title, row.original_title || ""].map(normalize);
        const exact = titles.includes(title);
        const prefix = titles.some((name) => name.startsWith(`${title} `));
        const difference = year && row.year ? Math.abs(year - row.year) : Infinity;
        return (exact ? 6 : prefix ? 3 : 0) + (difference === 0 ? 2 : difference === 1 ? 1 : 0);
    }
    return results.toSorted((a, b) => score(b) - score(a));
}
