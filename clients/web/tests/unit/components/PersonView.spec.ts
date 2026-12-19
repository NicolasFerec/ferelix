import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { reader } from "@/api/client";
import PersonView from "@/views/PersonView.vue";

vi.mock("vue-router", async (original) => ({
    ...(await original<typeof import("vue-router")>()),
    useRoute: () => ({ params: { id: "13" } }),
}));

afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
});

it.each([
    ["1980-05-26", null, "May 26, 1980 (44 years old) · Paris"],
    ["1980-05-25", null, "May 25, 1980 (45 years old) · Paris"],
    ["1980-05-25", "2020-05-24", "May 25, 1980 – May 24, 2020 (39 years old) · Paris"],
    [null, "2020-05-24", "May 24, 2020 · Paris"],
    ["1980-05-25", "invalid", "May 25, 1980 · Paris"],
    ["1980-02-31", null, "Paris"],
])("shows the age for birth %s and death %s", async (birthday, deathday, expected) => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2025, 4, 25));
    vi.spyOn(reader, "person").mockResolvedValue({
        name: "Ada",
        birthday,
        deathday,
        birthplace: "Paris",
        available: [],
        works: [],
        offline: false,
    });
    const view = mount(PersonView, {
        global: { stubs: { MenuBar: true, BackLink: true, PersonFilmography: true } },
    });
    await flushPromises();
    expect(view.get("header p").text()).toBe(expected);
    view.unmount();
});

it("shows only the TMDB department directly below the name", async () => {
    vi.spyOn(reader, "person").mockResolvedValue({
        name: "Ada",
        known_for_department: "Camera",
        available: [],
        works: [],
        offline: false,
    });
    const view = mount(PersonView, {
        global: { stubs: { MenuBar: true, BackLink: true, PersonFilmography: true } },
    });
    await flushPromises();
    expect(view.get("header h1 + p").text()).toBe("Cinematographer");
    view.unmount();
});

it.each([
    ["Acting", "male", "Acteur"],
    ["Acting", "female", "Actrice"],
    ["Directing", "female", "Réalisatrice"],
    ["Directing", "nonbinary", "Cinéaste"],
    ["Production", "male", "Producteur"],
    ["Production", "female", "Productrice"],
    ["Writing", null, "Scénariste"],
    ["Editing", "female", "Monteuse"],
    ["Visual Effects", "male", "Artiste des effets visuels"],
] as const)("localizes %s for %s", async (department, gender, expected) => {
    vi.spyOn(reader, "person").mockResolvedValue({
        name: "Ada",
        known_for_department: department,
        gender,
        available: [],
        works: [],
        offline: false,
    });
    const view = mount(PersonView, {
        global: { stubs: { MenuBar: true, BackLink: true, PersonFilmography: true } },
    });
    const i18n = view.vm.$i18n;
    const previous = i18n.locale;
    try {
        i18n.locale = "fr";
        await flushPromises();
        expect(view.get("header h1 + p").text()).toBe(expected);
    } finally {
        view.unmount();
        i18n.locale = previous;
    }
});
