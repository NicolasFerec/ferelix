import type { CatalogueFilters, CatalogueGroup, CatalogueRule } from "@/api/client";

export * from "./ruleFields";
export function asGroup(filters: CatalogueFilters): CatalogueGroup {
    if (filters.advanced)
        return { mode: filters.advanced.mode, rules: filters.advanced.rules.map((rule) => ({ ...rule })) };
    const rules: CatalogueRule[] = [];
    if (filters.watched != null) rules.push({ field: "watched", op: "eq", value: filters.watched });
    if (filters.preset) rules.push({ field: filters.preset, op: "eq", value: true });
    for (const field of ["director", "actor"] as const) {
        if (filters[field]) rules.push({ field, op: "eq", value: filters[field] });
    }
    if (filters.genres?.length === 1) rules.push({ field: "genre", op: "eq", value: filters.genres[0] });
    if (filters.year_from && filters.year_from === filters.year_to)
        rules.push({ field: "year", op: "eq", value: filters.year_from });
    else if (filters.year_from && filters.year_from % 10 === 0 && filters.year_to === filters.year_from + 9)
        rules.push({ field: "decade", op: "eq", value: filters.year_from });
    else {
        if (filters.year_from) rules.push({ field: "year", op: "gte", value: filters.year_from });
        if (filters.year_to) rules.push({ field: "year", op: "lte", value: filters.year_to });
    }
    if (filters.min_score != null) rules.push({ field: "score", op: "gte", value: filters.min_score });
    return { mode: "and", rules };
}
