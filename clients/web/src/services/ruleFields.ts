import type { components } from "../api/types";

type CatalogueRule = components["schemas"]["CatalogueRule"];
type CatalogueGroup = components["schemas"]["CatalogueGroup"];

export type RuleField = CatalogueRule["field"];
export const fieldTypes = {
    title: "text",
    original_title: "text",
    sort_title: "text",
    overview: "text",
    genre: "text",
    studio: "text",
    collection: "text",
    director: "text",
    actor: "text",
    country: "text",
    year: "year",
    decade: "year",
    added_year: "year",
    release_date: "date",
    added_date: "date",
    score: "score",
    rating: "rating",
    watched: "flag",
    unmatched: "flag",
    duplicates: "flag",
} as const satisfies Record<RuleField, string>;
export const fields = Object.keys(fieldTypes) as RuleField[];

export function operators(field: RuleField): CatalogueRule["op"][] {
    const type = fieldTypes[field];
    if (type === "text") return ["contains", "excludes", "eq", "ne", "starts", "ends"];
    if (type === "flag") return ["eq", "ne"];
    return ["eq", "ne", "gt", "gte", "lt", "lte"];
}
export function compatible(field: RuleField) {
    return fields.filter((other) => other !== field && fieldTypes[other] === fieldTypes[field]);
}
export function newRule(field: RuleField = "title"): CatalogueRule {
    return { field, op: operators(field)[0], value: fieldTypes[field] === "flag" ? true : "" };
}
export function bounds(field: RuleField) {
    switch (field) {
        case "rating":
            return { min: 1, max: 5, step: 1 };
        case "score":
            return { min: 0, max: 100, step: 1 };
        case "decade":
            return { min: 10, max: 9990, step: 10 };
        default:
            return { min: 1, max: 9999, step: 1 };
    }
}
export function validRule(rule: CatalogueRule): boolean {
    if (!rule || !fields.includes(rule.field) || !operators(rule.field).includes(rule.op)) return false;
    if (rule.other != null) return rule.value == null && compatible(rule.field).includes(rule.other);
    const value = rule.value;
    switch (fieldTypes[rule.field]) {
        case "flag":
            return typeof value === "boolean";
        case "text":
            return typeof value === "string" && !!value.trim() && value.length <= 250;
        case "date":
            return (
                typeof value === "string" &&
                /^\d{4}-\d\d-\d\d$/.test(value) &&
                !Number.isNaN(Date.parse(value)) &&
                new Date(value).toISOString().slice(0, 10) === value
            );
        default: {
            const { min, max, step } = bounds(rule.field);
            return (
                typeof value === "number" &&
                Number.isInteger(value) &&
                value >= min &&
                value <= max &&
                value % step === 0
            );
        }
    }
}
export function parseGroup(raw: unknown): CatalogueGroup | undefined {
    if (typeof raw !== "string") return;
    try {
        const group = JSON.parse(raw);
        if (
            ["and", "or"].includes(group?.mode) &&
            Array.isArray(group.rules) &&
            group.rules.length &&
            group.rules.length <= 20 &&
            group.rules.every(validRule)
        )
            return group;
    } catch {
        // A malformed link should still allow opening the library.
    }
}
