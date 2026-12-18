import { expect, it } from "vitest";
import { formatDirectors, formatReleaseDate, formatTmdbScore, formatVoteCount } from "@/services/mediaDisplay";

it("joins directors in the UI language without a serial comma", () => {
    const names = ["Ava Smith", "Ben Ward", "Cleo Fox"];
    expect(formatDirectors(names, "fr")).toBe("Ava Smith, Ben Ward et Cleo Fox");
    expect(formatDirectors(names, "en")).toBe("Ava Smith, Ben Ward and Cleo Fox");
    expect(formatDirectors([], "en")).toBe("");
});

it("groups matching family names and preserves names without a clear split", () => {
    const sisters = ["Lana Wachowski", "Lilly Wachowski"];
    expect(formatDirectors(sisters, "fr")).toBe("Lana et Lilly Wachowski");
    expect(formatDirectors(sisters, "en")).toBe("Lana and Lilly Wachowski");
    expect(formatDirectors(["Ava de Vries", "Zoë de Vries"], "fr")).toBe("Ava et Zoë de Vries");
    expect(formatDirectors(["Ava Smith", "Ben Ward Smith"], "en")).toBe("Ava Smith and Ben Ward Smith");
    expect(formatDirectors(["Smith", "Ava Smith"], "en")).toBe("Smith and Ava Smith");
    expect(formatDirectors(["李 安", "張 安"], "fr")).toBe("李 安 et 張 安");
});

it("formats compact French vote counts and rounds across units", () => {
    expect(formatVoteCount(29529, "fr")).toBe("29,5\u00a0K");
    expect(formatVoteCount(999999, "fr")).toBe("1\u00a0M");
});

it("refreshes catalogue formatters when the locale changes", () => {
    for (const locale of ["fr", "en", "en", "fr"]) {
        expect(formatTmdbScore(7.9, locale)).toBe(locale === "fr" ? "79\u00a0%" : "79%");
        expect(formatReleaseDate("2026-03-15", locale)).toBe(locale === "fr" ? "15 mars 2026" : "Mar 15, 2026");
    }
});
