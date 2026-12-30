import { describe, expect, it } from "vitest";
import en from "@/i18n/locales/en.json";
import fr from "@/i18n/locales/fr.json";

function messages(tree: object, prefix = ""): Record<string, string> {
    const result: Record<string, string> = {};
    for (const [key, value] of Object.entries(tree)) {
        const path = prefix + key;
        if (typeof value === "string") result[path] = value;
        else Object.assign(result, messages(value, path + "."));
    }
    return result;
}

// Plural forms may differ between languages, but must accept the same arguments.
function parameters(value: string) {
    return [...new Set(value.match(/\{\w+\}/g))].sort();
}

describe("application translations", () => {
    const english = messages(en);
    const french = messages(fr);

    it("covers both languages and keeps interpolation parameters", () => {
        expect(Object.keys(french).sort()).toEqual(Object.keys(english).sort());
        for (const [key, text] of Object.entries(french)) {
            expect(text.trim(), key).not.toBe("");
            expect(english[key].trim(), key).not.toBe("");
            expect(parameters(text), key).toEqual(parameters(english[key]));
        }
    });

    it("uses neutral or formal French", () => {
        const informal = /(?<!\p{L})(?:(?:tu|ton|ta|tes|toi|te)(?!\p{L})|t[’']\p{L})/iu;
        for (const [key, text] of Object.entries(french)) expect(text, key).not.toMatch(informal);
    });
});
