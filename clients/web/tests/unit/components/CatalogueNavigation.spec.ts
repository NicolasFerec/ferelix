import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, nextTick, ref } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";
import { activity, items, libraries, recommendationRows, type User } from "@/api/client";
import MediaRow from "@/components/MediaRow.vue";
import RecommendationRowForm from "@/components/RecommendationRowForm.vue";
import { useActivityConnection } from "@/composables/useActivity";
import LibraryView from "@/views/LibraryView.vue";

const account = ref<{ id: number } | null>({ id: 1 });
const loadUser = vi.fn();
const isAdmin = ref(false);
vi.mock("@/composables/useUser", () => ({ useUser: () => ({ user: account, loadUser, isAdmin }) }));
vi.mock("@/api/client", () => ({
    activity: { connect: vi.fn() },
    items: { artworkUrl: vi.fn(), list: vi.fn(), alphabet: vi.fn(), genres: vi.fn(), filterValues: vi.fn() },
    recommendationRows: { preview: vi.fn(), addLibraryRow: vi.fn() },
    libraries: {
        refreshMetadata: vi.fn().mockResolvedValue(1),
        scanLibrary: vi.fn(),
        getAllLibraries: vi.fn(),
        getLibraries: vi.fn(),
        getLibraryRows: vi.fn(),
        getLibraryItems: vi.fn(),
    },
}));
let wrapper: VueWrapper | undefined;
beforeEach(() => {
    vi.resetAllMocks();
    account.value = { id: 1 };
    isAdmin.value = false;
    const storage = new Map<string, string>();
    vi.spyOn(localStorage, "getItem").mockImplementation((key) => storage.get(key) ?? null);
    vi.spyOn(localStorage, "setItem").mockImplementation((key, value) => {
        storage.set(key, value);
    });
    vi.mocked(libraries.getLibraries).mockResolvedValue([{ id: 1, name: "Films", library_type: "movie" }] as never);
    vi.mocked(libraries.getLibraryRows).mockResolvedValue([]);
    vi.mocked(items.list).mockResolvedValue([]);
    vi.mocked(items.alphabet).mockResolvedValue({ A: 1 });
});
afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
});
async function openLibrary(path: string) {
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/library/:id", component: LibraryView }],
    });
    await router.push(path);
    wrapper = mount(LibraryView, {
        global: {
            plugins: [router],
            stubs: {
                MenuBar: true,
                LibraryForm: true,
                MediaRow: true,
                ItemCard: { props: ["item"], template: "<span @click=\"$emit('opened')\">{{ item.title }}</span>" },
            },
        },
    });
    await flushPromises();
    return router;
}
async function chooseSort(label: string, optionCount = 8) {
    const trigger = wrapper!.get('button[aria-haspopup="menu"]');
    expect(trigger.get("svg").classes()).not.toContain("rotate-180");
    await trigger.trigger("click");
    expect(trigger.get("svg").classes()).toContain("rotate-180");
    const options = wrapper!.findAll('[role="menuitemradio"]');
    expect(options).toHaveLength(optionCount);
    expect(wrapper!.findAll('[role="menuitemradio"] svg')).toHaveLength(1);
    await options.find((option) => option.text().includes(label))!.trigger("click");
    expect(trigger.get("svg").classes()).not.toContain("rotate-180");
    await flushPromises();
}

it("reverses the selected date criterion and shows the new direction", async () => {
    await openLibrary("/library/1?tab=library");
    const trigger = () => wrapper!.get('button[aria-haspopup="menu"]').attributes("aria-label");
    expect(trigger()).toContain("library.ascending");
    await chooseSort("library.sortAdded");
    expect(trigger()).toContain("library.descending");
    await chooseSort("library.sortAdded");
    expect(trigger()).toContain("library.ascending");
    expect(items.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "added_asc" }),
        expect.any(AbortSignal),
    );
});

it("does not fetch catalogue cards while showing recommendations", async () => {
    await openLibrary("/library/1");
    expect(libraries.getLibraryRows).toHaveBeenCalledOnce();
    expect(items.list).not.toHaveBeenCalled();
});
it("lets admins edit and scan the current library from its heading", async () => {
    isAdmin.value = true;
    await openLibrary("/library/1?tab=library");
    const trigger = wrapper!.get("main header button");
    async function choose(label: string) {
        await trigger.trigger("click");
        const menu = document.getElementById(trigger.attributes("aria-controls"))!;
        const action = Array.from(menu.querySelectorAll("button")).find((button) => button.textContent === label);
        expect(action).toBeDefined();
        action!.click();
        await flushPromises();
        expect(trigger.attributes("aria-expanded")).toBe("false");
    }
    await choose("libraries.actions.scan");
    expect(libraries.scanLibrary).toHaveBeenCalledExactlyOnceWith(1);
    await choose("metadata.refresh");
    expect(libraries.refreshMetadata).toHaveBeenCalledExactlyOnceWith(1);
    await choose("libraries.edit");
    const form = wrapper!.getComponent({ name: "LibraryForm" });
    expect(form.props("library")).toMatchObject({ id: 1, name: "Films" });
    vi.mocked(items.alphabet).mockResolvedValue({ H: 1 });
    vi.mocked(items.list).mockResolvedValue([{ id: 24, title: "HAPPY!", kind: "series" }] as never);
    form.vm.$emit("saved", { id: 1, name: "Séries", enabled: true, library_type: "tv_show" });
    await flushPromises();
    expect(wrapper!.get("main header h1").text()).toBe("Séries");
    expect(items.alphabet).toHaveBeenLastCalledWith(1, "series", expect.any(AbortSignal), { available_titles: true });
    expect(items.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ library_id: 1, kind: "series" }),
        expect.any(AbortSignal),
    );
    expect(wrapper!.get(".poster-grid").text()).toContain("HAPPY!");
    expect(wrapper!.find("library-form-stub").exists()).toBe(false);
});

it("keeps all library views visible and marks only the current tab", async () => {
    const router = await openLibrary("/library/1");
    const header = wrapper!.get("main header");
    expect(header.classes()).toContain("items-baseline");
    expect(header.find("button").exists()).toBe(false);
    expect(header.get("h1").text()).toBe("Films");
    expect(header.get("h1").classes()).not.toContain("md:sr-only");
    expect(header.get("nav").classes()).not.toContain("border-b");
    const tabs = header.findAll("nav a");
    expect(tabs.map((tab) => tab.text())).toEqual(["library.recommended", "library.title", "library.collections"]);
    const selected = () => header.findAll('[aria-current="page"]').map((tab) => tab.text());
    expect(selected()).toEqual(["library.recommended"]);
    await tabs[1].trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ tab: "library" });
    expect(selected()).toEqual(["library.title"]);
    vi.mocked(items.alphabet).mockResolvedValue({});
    await tabs[2].trigger("click");
    await flushPromises();
    expect(selected()).toEqual(["library.collections"]);
    expect(wrapper!.text()).toContain("library.noCollections");
    await tabs[0].trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ tab: "recommended" });
});

it.each(["movie", "series"])(
    "virtualizes collections in a %s library independently of title filters",
    async (library_type) => {
        largeLibrary();
        vi.mocked(libraries.getLibraries).mockResolvedValue([{ id: 2, name: "Test", library_type }] as never);
        const router = await openLibrary("/library/2?tab=collections&page=2&genre=Comedy");
        expect(router.currentRoute.value.query.page).toBeUndefined();
        expect(items.alphabet).toHaveBeenCalledWith(2, "collection", expect.any(AbortSignal), {});
        expect(items.list).toHaveBeenCalledExactlyOnceWith(
            { library_id: 2, kind: "collection", sort: "title", skip: 0, limit: 40 },
            expect.any(AbortSignal),
        );
        expect(wrapper!.find('a[href*="page="]').exists()).toBe(false);
        await wrapper!.findAll("nav button")[26].trigger("click");
        await flushPromises();
        expect(wrapper!.text()).toContain("Film 2601");
        for (const sort of ["count", "count_asc"]) {
            await chooseSort("library.sortCount", 7);
            expect(items.list).toHaveBeenLastCalledWith(
                expect.objectContaining({ sort, kind: "collection" }),
                expect.any(AbortSignal),
            );
            expect(wrapper!.find("nav button").exists()).toBe(false);
        }
        await chooseSort("library.sortAdded", 7);
        await router.push("/library/2?tab=library");
        await flushPromises();
        expect(items.list).toHaveBeenLastCalledWith(
            expect.objectContaining({ sort: "title" }),
            expect.any(AbortSignal),
        );
        await router.push("/library/2?tab=collections");
        await flushPromises();
        expect(items.list).toHaveBeenLastCalledWith(
            expect.objectContaining({ sort: "added", kind: "collection" }),
            expect.any(AbortSignal),
        );
    },
);
it.each([
    ["LatestAdded", "latest_added"],
    ["LatestRelease", "latest_release"],
    ["Progress", "progress"],
])("toggles the %s collection sort", async (label, key) => {
    await openLibrary("/library/1?tab=collections");
    for (const sort of [key, key + "_asc"]) {
        await chooseSort("library.sort" + label, 7);
        expect(items.list).toHaveBeenLastCalledWith(
            expect.objectContaining({ sort, kind: "collection" }),
            expect.any(AbortSignal),
        );
    }
});

it("restores the last tab per account and library, with explicit links taking priority", async () => {
    vi.mocked(libraries.getLibraries).mockResolvedValue([
        { id: 1, name: "Movies", library_type: "movie" },
        { id: 2, name: "TV", library_type: "series" },
    ] as never);
    const router = await openLibrary("/library/1?tab=collections&page=4");
    await router.push("/library/2");
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("recommended");
    await router.push("/library/1");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ tab: "collections" });
    await router.push("/library/1?tab=library");
    await flushPromises();
    expect(wrapper!.get('header [aria-current="page"]').text()).toBe("library.title");
    await router.push("/library/1");
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("library");
    wrapper!.unmount();
    account.value = { id: 2 };
    const other = await openLibrary("/library/1");
    expect(other.currentRoute.value.query.tab).toBe("recommended");
});

it("restores a saved tab after account loading without fetching recommendations first", async () => {
    await openLibrary("/library/1?tab=collections");
    wrapper!.unmount();
    account.value = null;
    loadUser.mockImplementation(async () => {
        account.value = { id: 1 };
    });
    const router = await openLibrary("/library/1");
    expect(router.currentRoute.value.query.tab).toBe("collections");
    expect(libraries.getLibraryRows).not.toHaveBeenCalled();
    expect(items.list).toHaveBeenCalledTimes(2);
});

it("keeps the previous tab in browser history even after a new selection", async () => {
    const router = await openLibrary("/library/1");
    await wrapper!.get('header a[href*="tab=collections"]').trigger("click");
    await flushPromises();
    router.back();
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("recommended");
});

function largeLibrary() {
    vi.mocked(items.alphabet).mockResolvedValue({ A: 2600, Z: 100 });
    vi.mocked(items.list).mockImplementation(
        async ({ skip = 0, limit = 0 }) =>
            Array.from({ length: Math.min(limit, 2700 - skip) }, (_, i) => ({
                id: skip + i + 1,
                title: `Film ${skip + i + 1}`,
                watched: false,
            })) as never,
    );
    let y = 0;
    vi.stubGlobal("scrollY", 0);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
        () => ({ top: 220 - y, width: 768 }) as DOMRect,
    );
    const scroll = vi.fn(({ top }) => {
        y = top;
        window.scrollY = top;
        window.dispatchEvent(new Event("scroll"));
    });
    vi.stubGlobal("scrollTo", scroll);
    return scroll;
}

it("virtualizes full rows and keeps selection while scrolling into another block", async () => {
    const scroll = largeLibrary();
    await openLibrary("/library/1?tab=library");
    expect(items.list).toHaveBeenCalledExactlyOnceWith(
        { library_id: 1, available_titles: true, kind: "movie", sort: "title", skip: 0, limit: 40 },
        expect.any(AbortSignal),
    );
    expect(wrapper!.find('a[href*="page=2"]').exists()).toBe(false);
    const cards = () => wrapper!.findAll(".poster-grid > .group\\/select");
    expect(cards().length % 4).toBe(0);
    expect(cards().length).toBeGreaterThan(0);
    await cards()[0].get("button").trigger("click");
    scroll({ top: 9500 });
    await flushPromises();
    expect(cards().length).toBeLessThan(50);
    expect(cards()[0].text()).not.toBe("Film 1");
    scroll({ top: 0 });
    await flushPromises();
    expect(cards()[0].get("button").attributes("aria-pressed")).toBe("true");
});

it("jumps directly to a distant letter and restores that window after a detail visit", async () => {
    const scroll = largeLibrary();
    const router = await openLibrary("/library/1?tab=library");
    const letters = () => wrapper!.findAll("nav button");
    expect(letters()[2].attributes("disabled")).toBeDefined();
    await letters()[26].trigger("click");
    await flushPromises();
    expect(wrapper!.text()).toContain("Film 2601");
    expect(router.currentRoute.value.query.page).toBeUndefined();
    expect(vi.mocked(items.list).mock.calls.map(([args]) => args.skip)).toEqual([0, 2560, 2600]);
    const position = window.scrollY;
    await wrapper!.get(".poster-grid span").trigger("click");
    wrapper!.unmount();
    scroll({ top: 0 });
    vi.mocked(items.list).mockClear();
    await openLibrary("/library/1?tab=library");
    expect(window.scrollY).toBe(position);
    expect(vi.mocked(items.list).mock.calls.map(([args]) => args.skip)).toEqual([2600, 2560]);
    await chooseSort("library.sortTitle");
    expect(letters()[0].text()).toBe("Z");
});

it("changes block size with the column count while keeping the previous anchor visible", async () => {
    const scroll = largeLibrary();
    await openLibrary("/library/1?tab=library");
    scroll({ top: 9500 });
    await flushPromises();
    vi.spyOn(window, "getComputedStyle").mockImplementation(() => {
        const styles = document.createElement("div").style;
        styles.setProperty("--poster-columns", "3");
        return styles;
    });
    window.dispatchEvent(new Event("resize"));
    await flushPromises();
    expect(items.list).toHaveBeenLastCalledWith(expect.objectContaining({ limit: 30 }), expect.any(AbortSignal));
    expect(wrapper!.text()).toContain("Film 105");
});

it("does not request more pages when a parallel filtered count is zero", async () => {
    vi.mocked(items.alphabet).mockResolvedValue({});
    await openLibrary("/library/1?tab=library&score=95");
    expect(items.list).toHaveBeenCalledTimes(1);
    expect(wrapper!.text()).toContain("filters.empty");
});

it("remembers a non-alphabetical order only for this account and library", async () => {
    await openLibrary("/library/1?tab=library");
    await chooseSort("library.sortRelease");
    await flushPromises();
    expect(wrapper!.find("nav button").exists()).toBe(false);
    wrapper!.unmount();
    await openLibrary("/library/1?tab=library");
    expect(items.list).toHaveBeenLastCalledWith(expect.objectContaining({ sort: "release" }), expect.any(AbortSignal));
    account.value = { id: 2 };
    await flushPromises();
    expect(items.list).toHaveBeenLastCalledWith(expect.objectContaining({ sort: "title" }), expect.any(AbortSignal));
});

async function filterButton(label: string) {
    await wrapper!
        .findAll("button")
        .find((button) => button.text() === label)!
        .trigger("click");
    await flushPromises();
}

async function openFilters() {
    const trigger = wrapper!.get("fieldset button[aria-expanded]");
    expect(trigger.get("svg").classes()).not.toContain("rotate-180");
    await trigger.trigger("click");
    expect(trigger.get("svg").classes()).toContain("rotate-180");
    await flushPromises();
}

it("combines a preset with local values and applies them to cards and letters", async () => {
    vi.mocked(items.filterValues).mockResolvedValue(["Action", "Comédie"]);
    const router = await openLibrary("/library/1?tab=library&page=3");
    await openFilters();
    expect(items.filterValues).not.toHaveBeenCalled();
    await filterButton("filters.unseen");
    await openFilters();
    await filterButton("filters.genre");
    expect(items.filterValues).toHaveBeenCalledWith(
        expect.objectContaining({ field: "genre", kind: "movie", library_id: 1 }),
        expect.any(AbortSignal),
    );
    await filterButton("Action");
    const filters = { genres: ["Action"], watched: false };
    expect(router.currentRoute.value.query).toEqual({ tab: "library", genre: ["Action"], watched: "false" });
    expect(items.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ ...filters, skip: 0 }),
        expect.any(AbortSignal),
    );
    expect(items.alphabet).toHaveBeenLastCalledWith(1, "movie", expect.any(AbortSignal), {
        available_titles: true,
        ...filters,
    });
    await filterButton("filters.reset");
    expect(router.currentRoute.value.query).toEqual({ tab: "library" });
    expect(items.alphabet).toHaveBeenLastCalledWith(1, "movie", expect.any(AbortSignal), { available_titles: true });
});

it("loads more directors on scroll and returns to the main menu with Escape", async () => {
    vi.mocked(items.filterValues)
        .mockResolvedValueOnce(Array.from({ length: 51 }, (_, n) => `Person ${n}`))
        .mockResolvedValueOnce(["Person 50"]);
    await openLibrary("/library/1?tab=library");
    await openFilters();
    await filterButton("filters.director");
    expect(wrapper!.text()).not.toContain("Person 50");
    await wrapper!.get("input[type=search] + div").trigger("scroll");
    await flushPromises();
    expect(items.filterValues).toHaveBeenLastCalledWith(
        expect.objectContaining({ field: "director", skip: 50 }),
        expect.any(AbortSignal),
    );
    expect(wrapper!.text()).toContain("Person 50");
    await wrapper!.get("input[type=search]").trigger("keydown", { key: "Escape" });
    expect(wrapper!.find("input[type=search]").exists()).toBe(false);
    expect(wrapper!.text()).toContain("filters.unmatched");
});

it("searches local actors and cancels outdated results", async () => {
    vi.useFakeTimers();
    try {
        vi.mocked(items.filterValues).mockResolvedValueOnce(["First"]).mockResolvedValueOnce(["Élodie"]);
        await openLibrary("/library/1?tab=library");
        await openFilters();
        await filterButton("filters.actor");
        await wrapper!.get('input[type="search"]').setValue("elod");
        await vi.advanceTimersByTimeAsync(210);
        expect(vi.mocked(items.filterValues).mock.calls[0][1].aborted).toBe(true);
        expect(items.filterValues).toHaveBeenLastCalledWith(
            expect.objectContaining({ field: "actor", q: "elod" }),
            expect.any(AbortSignal),
        );
        await filterButton("Élodie");
        expect(items.list).toHaveBeenLastCalledWith(
            expect.objectContaining({ actor: "Élodie" }),
            expect.any(AbortSignal),
        );
    } finally {
        vi.useRealTimers();
    }
});

it.each([
    ["year", "2021", 2021],
    ["decade", "2020", 2029],
] as const)("applies an inclusive %s range", async (field, value, end) => {
    vi.mocked(items.filterValues).mockResolvedValue([value]);
    await openLibrary("/library/1?tab=library&preset=duplicates");
    await openFilters();
    await filterButton(`filters.${field}`);
    await filterButton(field === "year" ? value : "filters.decadeLabel");
    expect(items.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ preset: "duplicates", year_from: Number(value), year_to: end }),
        expect.any(AbortSignal),
    );
});

it("combines advanced rules, compares fields and removes rules from both cards and alphabet", async () => {
    vi.useFakeTimers();
    try {
        isAdmin.value = true;
        const router = await openLibrary("/library/1?tab=library");
        await openFilters();
        await filterButton("filters.advanced");
        expect(wrapper!.find("section form").exists()).toBe(false);
        const control = (key: string, index = 0) => wrapper!.findAll(`[aria-label="rules.${key}"]`)[index];
        await control("mode").setValue("or");
        await control("value").setValue("Matrix");
        await control("add").trigger("click");
        await control("field", 1).setValue("release_date");
        expect(control("operator", 1).find('option[value="contains"]').exists()).toBe(false);
        expect(control("compare", 1).find('option[value="title"]').exists()).toBe(false);
        await control("operator", 1).setValue("lt");
        await control("compare", 1).setValue("added_date");
        await vi.advanceTimersByTimeAsync(300);
        const advanced = {
            mode: "or",
            rules: [
                { field: "title", op: "contains", value: "Matrix" },
                { field: "release_date", op: "lt", other: "added_date" },
            ],
        };
        expect(JSON.parse(String(router.currentRoute.value.query.rules))).toEqual(advanced);
        expect(items.list).toHaveBeenLastCalledWith(expect.objectContaining({ advanced }), expect.any(AbortSignal));
        expect(items.alphabet).toHaveBeenLastCalledWith(1, "movie", expect.any(AbortSignal), {
            available_titles: true,
            advanced,
        });
        await control("remove").trigger("click");
        await vi.advanceTimersByTimeAsync(300);
        expect(JSON.parse(String(router.currentRoute.value.query.rules)).rules).toEqual(advanced.rules.slice(1));
        await control("remove").trigger("click");
        await flushPromises();
        expect(router.currentRoute.value.query.rules).toBeUndefined();
    } finally {
        vi.useRealTimers();
    }
});

it("turns existing quick filters into editable advanced rules", async () => {
    await openLibrary("/library/1?tab=library&genre=Action&watched=false");
    await openFilters();
    await filterButton("filters.advanced");
    expect(
        wrapper!.findAll('[aria-label="rules.field"]').map((input) => (input.element as HTMLSelectElement).value),
    ).toEqual(["watched", "genre"]);
});

it("configures dynamic rows from the same advanced editor", async () => {
    vi.mocked(libraries.getAllLibraries).mockResolvedValue([{ id: 1, name: "Films", library_type: "movie" }] as never);
    wrapper = mount(RecommendationRowForm, {
        props: { libraryId: 1 },
        global: { stubs: { ModalDialog: { template: "<div><slot/><slot name='footer'/></div>" } } },
    });
    expect(JSON.parse(wrapper.get("#row-filterCriteria").attributes("placeholder"))).toMatchObject({ limit: 20 });
    await flushPromises();
    const control = (key: string, index = 0) => wrapper!.findAll(`[aria-label="rules.${key}"]`)[index];
    expect(wrapper.findAll('[aria-label="rules.field"]')).toHaveLength(1);
    expect((control("value").element as HTMLInputElement).required).toBe(false);
    const visibility = wrapper.findAll('input[type="checkbox"]');
    expect(visibility.map((input) => (input.element as HTMLInputElement).checked)).toEqual([false, true]);
    await visibility[0].setValue(true);
    await visibility[1].setValue(false);
    await control("field").setValue("score");
    await control("operator").setValue("gte");
    await control("value").setValue("80");
    await control("add").trigger("click");
    await control("field", 1).setValue("watched");
    await control("value", 1).setValue("false");
    await chooseSort("library.sortRelease");
    await wrapper!.get("#row-name").setValue("À voir");
    await wrapper!.get("form").trigger("submit");
    await flushPromises();
    expect(recommendationRows.addLibraryRow).toHaveBeenCalledWith(1, {
        name: "À voir",
        library_id: 1,
        visible_on_homepage: true,
        visible_on_recommend: false,
        filter_criteria: {
            sort: "release",
            limit: 20,
            catalogue: {
                advanced: {
                    mode: "and",
                    rules: [
                        { field: "score", op: "gte", value: 80 },
                        { field: "watched", op: "eq", value: false },
                    ],
                },
            },
        },
    });
});

it("ignores a stale window response after changing filters", async () => {
    let complete: (cards: never) => void = () => {};
    vi.mocked(items.list).mockReturnValueOnce(
        new Promise((resolve) => {
            complete = resolve;
        }),
    );
    const router = await openLibrary("/library/1?tab=library&page=2");
    vi.mocked(items.list).mockResolvedValue([{ id: 97, title: "Current page" }] as never);
    await router.push("/library/1?tab=library&score=80");
    await flushPromises();
    complete([{ id: 49, title: "Stale page" }] as never);
    await flushPromises();
    expect(wrapper?.text()).toContain("Current page");
    expect(wrapper?.text()).not.toContain("Stale page");
    expect(vi.mocked(items.list).mock.calls[0][1]?.aborted).toBe(true);
});
it("disables row arrows when there is no content left to scroll", async () => {
    let resized = () => {};
    vi.stubGlobal(
        "ResizeObserver",
        class {
            constructor(callback: () => void) {
                resized = callback;
            }
            observe() {}
            disconnect() {}
        },
    );
    wrapper = mount(MediaRow, {
        props: { displayName: "Films", items: [] },
        global: { stubs: { RouterLink: true, MediaCard: true } },
    });
    const scroller = wrapper.get(".overflow-x-auto");
    const element = scroller.element;
    Object.defineProperties(element, {
        scrollWidth: { value: 1000, configurable: true },
        clientWidth: { value: 500, configurable: true },
        scrollLeft: { value: 0, writable: true },
    });
    resized();
    await flushPromises();
    const buttons = wrapper.findAll("button");
    expect(buttons.map((button) => button.attributes("disabled") !== undefined)).toEqual([true, false]);
    element.scrollLeft = 500;
    await scroller.trigger("scroll");
    expect(buttons.map((button) => button.attributes("disabled") !== undefined)).toEqual([false, true]);
    Object.defineProperty(element, "scrollWidth", { value: 500 });
    element.scrollLeft = 0;
    resized();
    await flushPromises();
    expect(buttons.map((button) => button.attributes("disabled") !== undefined)).toEqual([true, true]);
});

it("finishes a slow background refresh and coalesces revisions received while busy", async () => {
    vi.useFakeTimers();
    const scope = effectScope();
    try {
        const socket = { close: vi.fn() } as unknown as WebSocket;
        vi.mocked(activity.connect).mockReturnValue(socket);
        scope.run(() => useActivityConnection(ref({ id: 1 } as User)));
        async function send(revision: number) {
            const data = JSON.stringify({ tasks: [], item_ids: [], file_ids: [], revision });
            socket.onmessage?.(new MessageEvent("message", { data }));
            await nextTick();
        }
        await send(1);
        vi.mocked(items.list).mockResolvedValueOnce([{ id: 1, title: "Initial" }] as never);
        await openLibrary("/library/1?tab=library");
        let complete!: (cards: never) => void;
        vi.mocked(items.list).mockReturnValueOnce(
            new Promise((resolve) => {
                complete = resolve;
            }),
        );
        await send(2);
        await vi.advanceTimersByTimeAsync(300);
        expect(items.list).toHaveBeenCalledTimes(2);
        await send(3);
        await vi.advanceTimersByTimeAsync(6000);
        await send(4);
        expect(vi.mocked(items.list).mock.calls[1][1]?.aborted).toBe(false);
        expect(wrapper?.text()).toContain("Initial");
        complete([{ id: 1, title: "Updated" }] as never);
        await flushPromises();
        expect(wrapper?.text()).toContain("Updated");
        await vi.advanceTimersByTimeAsync(1100);
        expect(items.list).toHaveBeenCalledTimes(3);
    } finally {
        scope.stop();
        vi.useRealTimers();
    }
});

it("opens a recommendation with its own order and full filters without changing the saved sort", async () => {
    const key = "ferelix:user:1:library:1:sort";
    localStorage.setItem(key, "release");
    const advanced = { mode: "or", rules: [{ field: "title", op: "contains", value: "A & B" }] };
    const catalogue = { genres: ["Action", "Comédie"], watched: false, min_score: 75, advanced };
    vi.mocked(libraries.getLibraryRows).mockResolvedValue([
        {
            playlist_id: 7,
            library_id: 1,
            name: "Test",
            display_name: "Test",
            items: [{ id: 5 }],
            browse: { catalogue, sort: "title_desc", limit: 1 },
        },
    ] as never);
    const router = await openLibrary("/library/1?tab=recommended");
    const link = wrapper!.getComponent(MediaRow).props("titleTo")!;
    await router.push(router.resolve(link).fullPath);
    await flushPromises();
    expect(items.alphabet).toHaveBeenLastCalledWith(1, "movie", expect.any(AbortSignal), {
        available_titles: true,
        ...catalogue,
    });
    expect(items.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ ...catalogue, sort: "title_desc", limit: 40 }),
        expect.any(AbortSignal),
    );
    expect(localStorage.getItem(key)).toBe("release");
    router.back();
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("recommended");
});

it.each([
    ["movie", "movie"],
    ["tv_show", "series"],
])("limits the %s grid and its index to local titles", async (library_type, kind) => {
    vi.mocked(libraries.getLibraries).mockResolvedValue([{ id: 1, name: "Local", library_type }] as never);
    await openLibrary("/library/1?tab=library");
    expect(items.alphabet).toHaveBeenCalledWith(1, kind, expect.any(AbortSignal), { available_titles: true });
    expect(items.list).toHaveBeenCalledWith(
        expect.objectContaining({ library_id: 1, kind, available_titles: true }),
        expect.any(AbortSignal),
    );
});

it("applies legacy row scope to counts and titles and clears it on reset", async () => {
    const router = await openLibrary("/library/1?tab=library&row=4&sort=row");
    expect(items.alphabet).toHaveBeenCalledWith(1, "movie", expect.any(AbortSignal), {
        available_titles: true,
        row_id: 4,
    });
    expect(items.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ row_id: 4, sort: "row" }),
        expect.any(AbortSignal),
    );
    await filterButton("filters.reset");
    expect(router.currentRoute.value.query).toEqual({ tab: "library" });
    expect(items.list).toHaveBeenLastCalledWith(expect.objectContaining({ sort: "title" }), expect.any(AbortSignal));
});

it("keeps availability implicit when clearing a recent additions filter", async () => {
    const router = await openLibrary("/library/1?tab=library&available=true&sort=added&watched=false");
    await filterButton("filters.reset");
    expect(wrapper!.get("fieldset button[aria-expanded]").attributes("title")).toBe("filters.everything");
    expect(wrapper!.text()).not.toContain("reader.onServer");
    expect(wrapper!.text()).not.toContain("filters.reset");
    expect(router.currentRoute.value.query.available).toBe("true");
    expect(items.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ available_titles: true, sort: "added" }),
        expect.any(AbortSignal),
    );
});

it.each([
    ["library", "release", "1999-03-31", "Mar 31, 1999"],
    ["library", "added_asc", "2024-06-03T12:00:00", "Jun 3, 2024"],
    ["library", "resolution", 2160, "4K"],
    ["library", "resolution_asc", 1080, "1080p"],
    ["library", "resolution", 360, "SD"],
    ["library", "bitrate", 41200000, "41.2 Mbps"],
    ["collections", "progress", 0, "0%"],
    ["collections", "progress_asc", 0.625, "62.5%"],
    ["collections", "count", 4, "4 items"],
    ["collections", "latest_release", "2004-01-03", "Jan 3, 2004"],
] as const)("shows %s card captions for %s", async (tab, sort, value, caption) => {
    vi.mocked(items.list).mockResolvedValue([{ id: 1, title: "Test", sort_value: value }] as never);
    if (tab === "collections") localStorage.setItem("ferelix:user:1:library:1:collections:sort", sort);
    await openLibrary(`/library/1?tab=${tab}&sort=${sort}`);
    expect(wrapper!.text()).toContain(caption);
    await chooseSort("library.sortTitle", tab === "collections" ? 7 : 8);
    expect(wrapper!.text()).not.toContain(caption);
});

it.each(["Duration", "Score"])("sorts by %s without adding a duplicate caption", async (label) => {
    vi.mocked(items.list).mockResolvedValue([{ id: 1, title: "Example", sort_value: 100 }] as never);
    await openLibrary("/library/1?tab=library");
    const height = () => wrapper!.get(".poster-grid").element.getAttribute("style");
    const initial = height();
    for (const suffix of ["", "_asc"]) {
        await chooseSort("library.sort" + label);
        expect(items.list).toHaveBeenLastCalledWith(
            expect.objectContaining({ sort: label.toLowerCase() + suffix }),
            expect.any(AbortSignal),
        );
        expect(height()).toBe(initial);
        expect(wrapper!.find(".group\\/select p").exists()).toBe(false);
    }
});

it.each(["library", "collections"])("keeps a stable shuffle and reshuffles %s on a second click", async (tab) => {
    const router = await openLibrary(`/library/1?tab=${tab}`);
    const count = tab === "collections" ? 7 : 8;
    const seedKey = tab === "collections" ? "collectionSeed" : "seed";
    await chooseSort("library.sortRandom", count);
    const seed = router.currentRoute.value.query[seedKey];
    expect(seed).toMatch(/^\d+$/);
    expect(items.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "random", seed: Number(seed) }),
        expect.any(AbortSignal),
    );
    expect(wrapper!.find("nav button").exists()).toBe(false);
    expect(wrapper!.get('button[aria-haspopup="menu"]').attributes("aria-label")).not.toMatch(/ascending|descending/);
    const path = router.currentRoute.value.fullPath;
    await chooseSort("library.sortRandom", count);
    expect(router.currentRoute.value.query[seedKey]).not.toBe(seed);
    await router.push(path);
    await flushPromises();
    expect(items.list).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "random", seed: Number(seed) }),
        expect.any(AbortSignal),
    );
    await chooseSort("library.sortTitle", count);
    expect(router.currentRoute.value.query[seedKey]).toBeUndefined();
});

it("keeps a recommendation shuffle across live updates and renews it on tab entry", async () => {
    vi.useFakeTimers();
    const scope = effectScope();
    try {
        const socket = { close: vi.fn() } as unknown as WebSocket;
        vi.mocked(activity.connect).mockReturnValue(socket);
        scope.run(() => useActivityConnection(ref({ id: 1 } as User)));
        async function send(revision: number) {
            const data = JSON.stringify({ tasks: [], item_ids: [], file_ids: [], revision });
            socket.onmessage?.(new MessageEvent("message", { data }));
            await nextTick();
        }
        await send(1);
        const router = await openLibrary("/library/1?tab=recommended");
        const calls = vi.mocked(libraries.getLibraryRows).mock.calls;
        const seed = calls[0][2];
        expect(seed).toEqual(expect.any(Number));
        await send(2);
        await vi.advanceTimersByTimeAsync(1200);
        expect(calls).toHaveLength(2);
        expect(calls[1][2]).toBe(seed);
        await router.push("/library/1?tab=library");
        await flushPromises();
        await router.push("/library/1?tab=recommended");
        await flushPromises();
        expect(calls).toHaveLength(3);
        expect(calls[2][2]).not.toBe(seed);
    } finally {
        scope.stop();
        vi.useRealTimers();
    }
});

it("retains posters for a quick tab switch and replaces them with a skeleton only on slow requests", async () => {
    vi.mocked(items.list).mockResolvedValueOnce([{ id: 1, title: "Movie" }] as never);
    const router = await openLibrary("/library/1?tab=library");
    vi.useFakeTimers();
    try {
        let finish!: (value: never) => void;
        vi.mocked(items.list).mockReturnValueOnce(
            new Promise((resolve) => {
                finish = resolve;
            }),
        );
        await router.push("/library/1?tab=collections");
        await flushPromises();
        expect(wrapper!.text()).toContain("Movie");
        expect(wrapper!.find(".empty-state").exists()).toBe(false);
        await vi.advanceTimersByTimeAsync(121);
        expect(wrapper!.text()).not.toContain("Movie");
        expect(wrapper!.findComponent({ name: "LoadingSkeleton" }).exists()).toBe(true);
        finish([{ id: 2, title: "Saga" }] as never);
        await flushPromises();
        expect(wrapper!.text()).toContain("Saga");
        expect(wrapper!.findComponent({ name: "LoadingSkeleton" }).exists()).toBe(false);
    } finally {
        vi.useRealTimers();
    }
});

it("retains the last preview across a transient sort failure and retries in the requested order", async () => {
    vi.useFakeTimers();
    vi.mocked(libraries.getAllLibraries).mockResolvedValue([{ id: 1, name: "Films", library_type: "movie" }] as never);
    const cards = ["Revolutions", "Resurrections", "Matrix"].map((title, id) => ({ title, id }));
    vi.mocked(recommendationRows.preview)
        .mockResolvedValueOnce(cards as never)
        .mockRejectedValueOnce(new TypeError("Network error"))
        .mockResolvedValueOnce([...cards].reverse() as never)
        .mockRejectedValueOnce({ status: 422 })
        .mockResolvedValueOnce([] as never);
    wrapper = mount(RecommendationRowForm, {
        props: { libraryId: 1 },
        global: { stubs: { ModalDialog: { template: "<div><slot/><slot name='footer'/></div>" } } },
    });
    await vi.advanceTimersByTimeAsync(350);
    const titles = () => wrapper!.findAll("p[title]").map((p) => p.text());
    expect(titles()).toEqual(["Revolutions", "Resurrections", "Matrix"]);
    await chooseSort("library.sortTitle");
    await vi.advanceTimersByTimeAsync(350);
    expect(titles()).toHaveLength(3);
    await vi.advanceTimersByTimeAsync(1000);
    expect(vi.mocked(recommendationRows.preview).mock.lastCall?.[1].sort).toBe("title");
    expect(titles()).toEqual(["Matrix", "Resurrections", "Revolutions"]);
    await chooseSort("library.sortTitle");
    await vi.advanceTimersByTimeAsync(350);
    expect(titles()).toHaveLength(3);
    await wrapper.get('[role="alert"] button').trigger("click");
    await vi.advanceTimersByTimeAsync(350);
    expect(titles()).toHaveLength(0);
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
});

it.each([
    ["movie", "recentMovies"],
    ["tv_show", "recentSeries"],
])("opens the %s release shelf with its release cutoff", async (library_type, label) => {
    vi.mocked(libraries.getLibraries).mockResolvedValue([{ id: 1, name: "Library", library_type }] as never);
    const advanced = { mode: "and", rules: [{ field: "release_date", op: "lte", value: "2026-01-01" }] };
    vi.mocked(libraries.getLibraryRows).mockResolvedValue([
        {
            playlist_id: 1,
            library_id: 1,
            name: "Recently Released in %LIBRARY_NAME%",
            items: [{ id: 5 }],
            browse: { sort: "release", catalogue: { available_titles: true, advanced } },
        },
    ] as never);
    await openLibrary("/library/1?tab=recommended");
    const shelf = wrapper!.getComponent(MediaRow);
    expect(shelf.props("displayName")).toContain("recommendationRows." + label);
    expect(shelf.props("titleTo")).toMatchObject({
        query: { sort: "release", available: "true", rules: JSON.stringify(advanced) },
    });
});

it("skips empty recommendations while preserving populated rows", async () => {
    vi.mocked(libraries.getLibraryRows).mockResolvedValue([
        { playlist_id: 1, library_id: 1, name: "Empty", display_name: "Empty", items: [] },
        { playlist_id: 2, library_id: 1, name: "Mix", display_name: "Mix", items: [{ id: 5 }] },
    ] as never);
    await openLibrary("/library/1?tab=recommended");
    expect(wrapper!.findAllComponents(MediaRow).map((row) => row.props("displayName"))).toEqual(["Mix"]);
});

it("clamps row limits immediately and allows clearing the input while editing", async () => {
    vi.useFakeTimers();
    vi.mocked(libraries.getAllLibraries).mockResolvedValue([{ id: 1, name: "Films", library_type: "movie" }] as never);
    vi.mocked(recommendationRows.preview).mockResolvedValue([{ id: 1, title: "Matrix" }] as never);
    wrapper = mount(RecommendationRowForm, {
        props: { libraryId: 1 },
        global: { stubs: { ModalDialog: { template: "<div><slot/><slot name='footer'/></div>" } } },
    });
    await vi.advanceTimersByTimeAsync(350);
    await wrapper.get("#row-name").setValue("Mix");
    const limit = wrapper.get('input[max="100"]');
    expect((limit.element as HTMLInputElement).value).toBe("20");
    const save = wrapper.get('button[type="submit"]');
    await limit.setValue("");
    await vi.advanceTimersByTimeAsync(500);
    expect(limit.attributes("aria-invalid")).toBe("true");
    expect(wrapper.get('[role="alert"]').attributes("id")).toBe(limit.attributes("aria-describedby"));
    expect(save.attributes("disabled")).toBeDefined();
    expect(wrapper.text()).toContain("Matrix");
    await wrapper.get("form").trigger("submit");
    expect(recommendationRows.preview).toHaveBeenCalledOnce();
    expect(recommendationRows.addLibraryRow).not.toHaveBeenCalled();
    for (const [typed, value] of [
        [101, 100],
        [1000, 100],
        [0, 1],
        [-2, 1],
        [4.5, 4],
        [24, 24],
    ]) {
        await limit.setValue(String(typed));
        expect((limit.element as HTMLInputElement).value).toBe(String(value));
        await vi.advanceTimersByTimeAsync(350);
        expect(wrapper.find('[role="alert"]').exists()).toBe(false);
        expect(save.attributes("disabled")).toBeUndefined();
        expect(vi.mocked(recommendationRows.preview).mock.lastCall?.[1].limit).toBe(value);
    }
});

it("starts a filtered page without waiting for alphabet counts", async () => {
    let finish!: () => void;
    vi.mocked(items.alphabet).mockImplementationOnce(
        () =>
            new Promise((resolve) => {
                finish = () => resolve({ A: 1 });
            }),
    );
    await openLibrary("/library/1?tab=library&watched=false");
    expect(items.list).toHaveBeenCalledWith(
        expect.objectContaining({ watched: false, skip: 0 }),
        expect.any(AbortSignal),
    );
    finish();
    await flushPromises();
    expect(items.list).toHaveBeenCalledTimes(1);
});

it("starts recommendations while the shared menu directory is still loading", async () => {
    const directory = Promise.withResolvers<Awaited<ReturnType<typeof libraries.getLibraries>>>();
    vi.mocked(libraries.getLibraries).mockReturnValueOnce(directory.promise);
    await openLibrary("/library/1?tab=recommended");
    expect(libraries.getLibraryRows).toHaveBeenCalledOnce();
    directory.resolve([{ id: 1, name: "Films", library_type: "movie" }] as never);
    await flushPromises();
    expect(libraries.getLibraries).toHaveBeenCalledOnce();
    expect(wrapper!.getComponent({ name: "MenuBar" }).props("menuLibraries")).toMatchObject([{ id: 1 }]);
});
