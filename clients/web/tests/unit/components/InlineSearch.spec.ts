import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { type ItemCard, items } from "@/api/client";
import InlineSearch from "@/components/InlineSearch.vue";

vi.mock("@/api/client", () => ({
    items: { list: vi.fn(), artworkUrl: (url: string | null | undefined) => (url ? `${url}&api_key=test` : null) },
}));
function card(id: number, title: string, overrides: Partial<ItemCard> = {}): ItemCard {
    return {
        id,
        kind: "movie",
        title,
        availability: "available",
        watched: false,
        state_revision: 0,
        position_seconds: 0,
        progress_percent: 0,
        resume_active: false,
        hierarchy_complete: true,
        metadata_status: "ready",
        ...overrides,
    };
}
let wrapper: VueWrapper | undefined;
beforeEach(() => {
    vi.useFakeTimers();
    vi.resetAllMocks();
    vi.mocked(items.list).mockResolvedValue([]);
});
afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    vi.useRealTimers();
});
async function open(initialPath = "/") {
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [
            { path: "/", name: "home", component: { template: "<div/>" } },
            { path: "/search", name: "search", component: { template: "<div/>" } },
            { path: "/items/:id", name: "item-detail", component: { template: "<div/>" } },
        ],
    });
    await router.push(initialPath);
    const view = mount(InlineSearch, { attachTo: document.body, global: { plugins: [router] } });
    wrapper = view;
    view.get("input").element.focus();
    return { view, router };
}
it("opens in place and only requests five suggestions after typing settles", async () => {
    const { view, router } = await open();
    expect(document.activeElement).toBe(view.get("input").element);
    expect(items.list).not.toHaveBeenCalled();
    await view.get("input").setValue("Mat");
    await vi.advanceTimersByTimeAsync(100);
    await view.get("input").setValue("Matrix");
    await vi.advanceTimersByTimeAsync(250);
    expect(items.list).toHaveBeenCalledExactlyOnceWith(
        { q: "Matrix", skip: 0, limit: 5, available_titles: true },
        expect.any(AbortSignal),
    );
    expect(router.currentRoute.value.path).toBe("/");
});
it("submits the trimmed query to the full search page without waiting for suggestions", async () => {
    const { view, router } = await open();
    await view.get("input").setValue(" Matrix ");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/search?q=Matrix");
    expect(view.find("#inline-search-panel").exists()).toBe(false);
    await vi.advanceTimersByTimeAsync(250);
    expect(items.list).not.toHaveBeenCalled();
});
it("opens all results from the link and closes the preview", async () => {
    const { view, router } = await open();
    await view.get("input").setValue("Matrix");
    expect(view.get("[data-search-all] svg").attributes("aria-hidden")).toBe("true");
    await view.get("[data-search-all]").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/search?q=Matrix");
    expect(view.find("#inline-search-panel").exists()).toBe(false);
});
it("ignores late responses and clears stale suggestions as soon as the query changes", async () => {
    let finish: (value: ItemCard[]) => void = () => {};
    vi.mocked(items.list).mockReturnValueOnce(
        new Promise((resolve) => {
            finish = resolve;
        }),
    );
    const { view } = await open();
    await view.get("input").setValue("old");
    await vi.advanceTimersByTimeAsync(250);
    const signal = vi.mocked(items.list).mock.calls[0][1];
    vi.mocked(items.list).mockResolvedValue([card(2, "Current")]);
    await view.get("input").setValue("current");
    expect(signal?.aborted).toBe(true);
    await vi.advanceTimersByTimeAsync(250);
    finish([card(1, "Obsolete")]);
    await flushPromises();
    expect(view.text()).toContain("Current");
    expect(view.text()).not.toContain("Obsolete");
    await view.get("input").setValue("new");
    expect(view.find("[data-search-result]").exists()).toBe(false);
});
it("supports arrow navigation, Escape focus restoration and cancels work on close", async () => {
    vi.mocked(items.list).mockResolvedValue([card(2, "Matrix")]);
    const { view } = await open();
    await view.get("input").setValue("matrix");
    await vi.advanceTimersByTimeAsync(250);
    await view.get("input").trigger("keydown", { key: "ArrowDown" });
    expect(document.activeElement).toBe(view.get("[data-search-result]").element);
    await view.get("[data-search-result]").trigger("keydown", { key: "Escape" });
    expect(view.find("#inline-search-panel").exists()).toBe(false);
    expect(document.activeElement).toBe(view.get("input").element);
    expect(vi.mocked(items.list).mock.calls[0][1]?.aborted).toBe(true);
});
it("shows an error and lets the user retry without leaving the page", async () => {
    vi.mocked(items.list).mockRejectedValueOnce(new Error("Offline"));
    const { view, router } = await open();
    await view.get("input").setValue("matrix");
    await vi.advanceTimersByTimeAsync(250);
    expect(view.find('[role="alert"]').exists()).toBe(true);
    await view.get('[role="alert"] button').trigger("click");
    await vi.advanceTimersByTimeAsync(250);
    expect(items.list).toHaveBeenCalledTimes(2);
    expect(view.find('[role="alert"]').exists()).toBe(false);
    expect(router.currentRoute.value.path).toBe("/");
});

it("shows the localized catalogue title and artwork and opens its logical detail instead of the file", async () => {
    vi.mocked(items.list).mockResolvedValue([
        card(42, "Le Voyage de Chihiro", {
            original_title: "千と千尋の神隠し",
            year: 2001,
            playable_file_id: 7,
            poster_url: "/api/v1/items/42/images/poster?v=hash",
        }),
    ]);
    const { view, router } = await open();
    await view.get("input").setValue("Chihiro");
    await vi.advanceTimersByTimeAsync(250);
    expect(items.list).toHaveBeenCalledExactlyOnceWith(
        { q: "Chihiro", skip: 0, limit: 5, available_titles: true },
        expect.any(AbortSignal),
    );
    const result = view.get("[data-search-result]");
    expect(result.text()).toContain("Le Voyage de Chihiro");
    expect(result.text()).toContain("2001");
    expect(result.get("img").attributes("src")).toBe("/api/v1/items/42/images/poster?v=hash&api_key=test");
    await result.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("item-detail");
    expect(router.currentRoute.value.params.id).toBe("42");
    expect(router.currentRoute.value.query.returnTo).toBe("/search?q=Chihiro");
    expect(view.find("#inline-search-panel").exists()).toBe(false);
});
it("opens a series without a direct file or an image", async () => {
    vi.mocked(items.list).mockResolvedValue([
        card(91, "Série sans affiche", {
            kind: "series",
            playable_file_id: null,
            poster_url: null,
        }),
    ]);
    const { view, router } = await open();
    await view.get("input").setValue("Série");
    await vi.advanceTimersByTimeAsync(250);
    const result = view.get("[data-search-result]");
    expect(result.text()).toContain("Série sans affiche");
    expect(result.find("img").exists()).toBe(false);
    expect(result.find("svg[aria-hidden=true]").exists()).toBe(true);
    await result.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/items/91");
});

it("limits a prefilled full search and skips quick suggestions", async () => {
    const { view } = await open(`/search?q=${"a".repeat(201)}`);
    await vi.advanceTimersByTimeAsync(250);
    expect(view.get("input").element.value).toBe("a".repeat(200));
    expect(items.list).not.toHaveBeenCalled();
    expect(view.find("#inline-search-panel").exists()).toBe(false);
});
it("closes when selecting the current item even without a route change", async () => {
    vi.mocked(items.list).mockResolvedValue([card(42, "Matrix")]);
    const { view } = await open("/items/42?returnTo=/search?q%3DMatrix");
    await view.get("input").setValue("Matrix");
    await vi.advanceTimersByTimeAsync(250);
    await view.get("[data-search-result]").trigger("click");
    await flushPromises();
    expect(view.find("#inline-search-panel").exists()).toBe(false);
});

it("opens the full search from the magnifying glass even without a query", async () => {
    const { view, router } = await open();
    await view.get("button[type=submit]").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/search");
    expect(items.list).not.toHaveBeenCalled();
});
