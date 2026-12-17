import { expect, it } from "vitest";
import { audioFlag } from "@/services/trackFlags";

it.each([
    ["fre", "fr", "Français VFF AC3 5.1", "FR"],
    ["fre", "fr", "Français VFQ EAC3 5.1", "CA"],
    ["fr-CA", "fr", "VFF", "FR"],
    ["fr_CA", "fr", "Commentaire", "CA"],
    ["fre", "fr", "VFI", undefined],
    ["fre", "fr", "VFF / VFQ", undefined],
    ["fre", "en", "English DTS 5.1", "GB"],
    ["en-US", "en", "English", "US"],
    ["pt-PT", "pt", "", "PT"],
    ["jpn", "ja", "", "JP"],
    ["und", undefined, "", undefined],
    ["not a tag", undefined, "", undefined],
])("uses language and region for %s / %s / %s", (language, effective_language, title, expected) => {
    expect(audioFlag({ id: 1, stream_index: 1, language, effective_language, title })).toBe(expected);
});
