import type { metadata } from "@/api/client";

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

export function rankSuggestions(results: Matches, query: string, year?: number, fileMinutes?: number): Matches {
    const title = normalize(query);
    function score(row: Matches[number]) {
        const titles = [row.title, row.original_title || ""].map(normalize);
        const exact = titles.includes(title);
        const prefix = titles.some((name) => name.startsWith(`${title} `));
        const difference = year && row.year ? Math.abs(year - row.year) : Infinity;
        let runtimeBonus = 0;
        if (fileMinutes && fileMinutes > 0 && row.runtime && row.runtime > 0) {
            const delta = Math.abs(fileMinutes - row.runtime);
            // Allow rounding to minutes and the ~4% speedup of a PAL transfer.
            if (delta <= 2) runtimeBonus = 2;
            else if (delta <= fileMinutes * 0.05) runtimeBonus = 1;
        }
        return (exact ? 6 : prefix ? 3 : 0) + (difference === 0 ? 2 : difference === 1 ? 1 : 0) + runtimeBonus;
    }
    return results.toSorted((a, b) => score(b) - score(a));
}
