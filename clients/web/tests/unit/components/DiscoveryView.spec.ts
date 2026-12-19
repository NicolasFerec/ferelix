import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { items, reader, watchlist } from "@/api/client";
import InlineSearch from "@/components/InlineSearch.vue";
import DiscoveryView from "@/views/DiscoveryView.vue";

vi.mock("@/api/client", () => ({
    reader: { discover: vi.fn() },
    media: { getThumbnailUrl: () => "/thumbnail" },
    items: { list: vi.fn(), artworkUrl: () => null },
    watchlist: { page: vi.fn(), acknowledge: vi.fn() },
}));
const localMovie = { kind: "movie", watched: false, state_revision: 0, availability: "available" };
let wrapper: VueWrapper | undefined;
beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(reader.discover).mockResolvedValue({ results: [], has_more: false, offline: false });
    vi.mocked(items.list).mockResolvedValue([]);
    vi.mocked(watchlist.page).mockResolvedValue({ available: [], unavailable: [], has_more: false });
});
afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    vi.useRealTimers();
    vi.unstubAllGlobals();
});
async function open(path: string) {
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [
            { path: "/people/:id", name: "person", component: { template: "<div />" } },
            { path: "/search", name: "search", component: DiscoveryView },
            { path: "/discovery/:kind/:id", name: "remote-detail", component: { template: "<div />" } },
            { path: "/watchlist", name: "watchlist", component: DiscoveryView },
            { path: "/player/:id", name: "player", component: { template: "<div />" } },
            { path: "/items/:id", name: "item-detail", component: { template: "<div />" } },
        ],
    });
    await router.push(path);
    const view = mount(DiscoveryView, {
        global: { plugins: [router], stubs: { MenuBar: InlineSearch, WatchStateMenu: true } },
    });
    wrapper = view;
    await flushPromises();
    return { router, wrapper: view };
}
it("debounces global server search and finds a film outside a loaded library page", async () => {
    vi.useFakeTimers();
    vi.mocked(items.list).mockResolvedValue([{ id: 500, ...localMovie, title: "Matrix.1999.mkv" }] as never);
    const { router, wrapper } = await open("/search");
    expect(items.list).not.toHaveBeenCalled();
    const field = wrapper.get('input[type="search"]');
    await field.setValue("Mat");
    await vi.advanceTimersByTimeAsync(200);
    await field.setValue("Matrix");
    await vi.advanceTimersByTimeAsync(299);
    expect(items.list).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    await flushPromises();
    expect(items.list).toHaveBeenCalledOnce();
    expect(items.list).toHaveBeenCalledWith(
        { q: "Matrix", available_titles: true, skip: 0, limit: 49 },
        expect.any(AbortSignal),
    );
    expect(router.currentRoute.value.query.q).toBe("Matrix");
    expect(wrapper.findAll("input")).toHaveLength(1);
    expect(wrapper.get("h1").text()).toBe("Results for “Matrix”");
    expect(wrapper.find("#inline-search-panel").exists()).toBe(false);
    const link = wrapper.get('a[href^="/items/500"]');
    expect(link.attributes("href")).toContain("returnTo=/search?q=Matrix");
});
function trackScroll() {
    let intersect = () => {};
    vi.stubGlobal(
        "IntersectionObserver",
        class {
            constructor(callback: (entries: { isIntersecting: boolean }[]) => void) {
                intersect = () => callback([{ isIntersecting: true }]);
            }
            observe() {}
            disconnect() {}
        },
    );
    return () => intersect();
}
it("appends full rows from the catalogue without changing the URL", async () => {
    const scroll = trackScroll();
    vi.spyOn(window, "getComputedStyle").mockReturnValue({
        gridTemplateColumns: "100px ".repeat(7),
    } as CSSStyleDeclaration);
    vi.mocked(items.list)
        .mockResolvedValueOnce(
            Array.from({ length: 43 }, (_, id) => ({ id: id + 1, ...localMovie, title: "Movie" })) as never,
        )
        .mockResolvedValueOnce([{ id: 43, ...localMovie, title: "Last" }] as never);
    const { router, wrapper } = await open("/search?q=film");
    expect(items.list).toHaveBeenCalledWith(
        { q: "film", available_titles: true, skip: 0, limit: 43 },
        expect.any(AbortSignal),
    );
    expect(wrapper.findAll(".item-card")).toHaveLength(42);
    scroll();
    scroll();
    await flushPromises();
    expect(wrapper.findAll(".item-card")).toHaveLength(43);
    expect(items.list).toHaveBeenLastCalledWith(
        { q: "film", available_titles: true, skip: 42, limit: 43 },
        expect.any(AbortSignal),
    );
    expect(router.currentRoute.value.fullPath).toBe("/search?q=film");
    vi.mocked(window.getComputedStyle).mockRestore();
});
it("aborts obsolete searches and ignores late responses", async () => {
    vi.useFakeTimers();
    let complete: (cards: never) => void = () => {};
    vi.mocked(items.list).mockReturnValueOnce(
        new Promise((resolve) => {
            complete = resolve;
        }),
    );
    const { wrapper } = await open("/search?q=old");
    vi.mocked(items.list).mockResolvedValue([{ id: 2, ...localMovie, title: "Current result" }] as never);
    await wrapper.get("input").setValue("current");
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    expect(vi.mocked(items.list).mock.calls[0][1]?.aborted).toBe(true);
    complete([{ id: 1, ...localMovie, title: "Obsolete result" }] as never);
    await flushPromises();
    expect(wrapper.text()).toContain("Current result");
    expect(wrapper.text()).not.toContain("Obsolete result");
});
it("keeps the current request usable when typing and restoring the same query", async () => {
    vi.useFakeTimers();
    let complete: (cards: never) => void = () => {};
    vi.mocked(items.list).mockReturnValueOnce(
        new Promise((resolve) => {
            complete = resolve;
        }),
    );
    const { wrapper } = await open("/search?q=film");
    await wrapper.get("input").setValue("films");
    await wrapper.get("input").setValue("film");
    complete([{ id: 1, ...localMovie, title: "Restored result" }] as never);
    await flushPromises();
    expect(wrapper.text()).toContain("Restored result");
    expect(items.list).toHaveBeenCalledOnce();
});
it("offers retry after a search error", async () => {
    vi.mocked(items.list).mockRejectedValueOnce(new Error("Unavailable"));
    const { wrapper } = await open("/search?q=film");
    expect(wrapper.find('[role="alert"]').exists()).toBe(true);
    await wrapper.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(items.list).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
});
it("loads a personal list page without searching the catalogue", async () => {
    const { wrapper } = await open("/watchlist?page=2");
    expect(watchlist.page).toHaveBeenCalledWith(48, 48, "added", expect.any(AbortSignal));
    expect(items.list).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("watchlist.empty");
});

it("keeps pending titles clickable and acknowledges arrivals only when opened", async () => {
    vi.mocked(watchlist.page).mockResolvedValue({
        available: [
            {
                added_at: "2026-04-04T06:00:00",
                release_date: "2001-04-28",
                card: {
                    kind: "movie",
                    tmdb_id: 42,
                    title: "Now here",
                    poster: null,
                    year: 2001,
                    item_id: 15,
                    new_arrival: true,
                    item: {
                        id: 15,
                        kind: "movie",
                        title: "Local title",
                        playable_file_id: 55,
                        availability: "available",
                        watched: false,
                        watched_episode_count: 0,
                        state_revision: 0,
                        position_seconds: 30,
                        progress_percent: 5,
                        resume_active: true,
                        hierarchy_complete: true,
                        metadata_status: "ready",
                    },
                },
            },
        ],
        unavailable: [
            {
                added_at: "2026-04-12T06:00:00",
                release_date: "2020-05-01",
                card: {
                    kind: "series",
                    tmdb_id: 42,
                    title: "Waiting",
                    poster: null,
                    year: 2020,
                    item_id: null,
                    new_arrival: false,
                },
            },
        ],
        has_more: false,
    });
    const { wrapper } = await open("/watchlist");
    expect(wrapper.text()).not.toContain("watchlist.empty");
    const grids = wrapper.findAll("section .poster-grid");
    expect(grids).toHaveLength(2);
    expect(grids[0].text()).toContain("Local title");
    expect(grids[0].text()).not.toContain("Waiting");
    expect(grids[1].text()).toContain("Waiting");
    expect(grids[1].text()).not.toContain("Local title");
    const waiting = wrapper.get('a[href^="/discovery/series/42"]');
    expect(waiting.attributes("aria-label")).toBe("Waiting");
    expect(waiting.find("svg[aria-hidden=true]").exists()).toBe(true);
    expect(wrapper.findAll(".item-card")).toHaveLength(1);
    expect(wrapper.get(".item-card h3").text()).toBe("Local title");
    expect(wrapper.get('.item-card a[href^="/player/55"]').attributes("href")).toContain("position=30");
    expect(wrapper.get('[role="progressbar"]').attributes("aria-valuenow")).toBe("5");
    expect(watchlist.acknowledge).not.toHaveBeenCalled();
    await wrapper.get('a[href^="/items/15"]').trigger("click");
    expect(watchlist.acknowledge).toHaveBeenCalledWith(expect.objectContaining({ kind: "movie", tmdb_id: 42 }));
});

it("links people and remote results and follows TMDB pagination without local matches", async () => {
    const scroll = trackScroll();
    vi.mocked(reader.discover).mockResolvedValueOnce({
        results: [
            { kind: "person", id: 33, name: "Ada", portrait: null },
            { id: 42, title: "Test", kind: "series", year: 2020, poster: null, tmdb_score: 8 },
        ],
        has_more: true,
        offline: false,
    });
    const { wrapper } = await open("/search?q=Test");
    expect(wrapper.get('a[href="/people/33"]').text()).toContain("Ada");
    expect(wrapper.get('a[href^="/discovery/series/42"]').attributes("href")).toContain("returnTo=/search?q=Test");
    expect(wrapper.text()).toContain("80%");
    expect(wrapper.text()).not.toContain("discovery.noResults");
    scroll();
    await flushPromises();
    expect(reader.discover).toHaveBeenLastCalledWith("Test", expect.any(String), 2, expect.any(AbortSignal));
    expect(wrapper.text()).toContain("Ada");
});

it("keeps local results while TMDB is unavailable and retries only TMDB", async () => {
    vi.mocked(items.list).mockResolvedValue([{ id: 1, ...localMovie, title: "Local movie" }] as never);
    vi.mocked(reader.discover).mockResolvedValueOnce({ offline: true, has_more: false });
    const { wrapper } = await open("/search?q=Local");
    expect(wrapper.text()).toContain("Local movie");
    await wrapper.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(items.list).toHaveBeenCalledOnce();
    expect(reader.discover).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
});

it("never calls TMDB for a blank search or the Watchlist", async () => {
    const { router } = await open("/search");
    await router.push("/watchlist");
    await flushPromises();
    expect(reader.discover).not.toHaveBeenCalled();
});

it("buffers remote rows across resizes, deduplicates results and releases the final partial row", async () => {
    const scroll = trackScroll();
    const style = vi
        .spyOn(window, "getComputedStyle")
        .mockReturnValue({ gridTemplateColumns: "100px 100px 100px" } as CSSStyleDeclaration);
    const results = Array.from({ length: 5 }, (_, id) => ({
        kind: "movie" as const,
        id: id + 1,
        title: "Movie " + id,
        poster: null,
        year: null,
        tmdb_score: null,
    }));
    vi.mocked(reader.discover)
        .mockResolvedValueOnce({ results, has_more: true, offline: false })
        .mockResolvedValueOnce({ results, has_more: false, offline: false });
    try {
        const { wrapper } = await open("/search?q=Actor");
        expect(wrapper.findAll('a[href^="/discovery/movie/"]')).toHaveLength(3);
        style.mockReturnValue({ gridTemplateColumns: "100px 100px" } as CSSStyleDeclaration);
        window.dispatchEvent(new Event("resize"));
        await flushPromises();
        expect(wrapper.findAll('a[href^="/discovery/movie/"]')).toHaveLength(4);
        scroll();
        await flushPromises();
        expect(wrapper.findAll('a[href^="/discovery/movie/"]')).toHaveLength(5);
    } finally {
        style.mockRestore();
    }
});

it("places the people carousel between local matches and the external title grid", async () => {
    vi.mocked(items.list).mockResolvedValue([{ id: 8, ...localMovie, title: "Local movie" }] as never);
    vi.mocked(reader.discover).mockResolvedValueOnce({
        results: [
            { kind: "movie", id: 33, title: "Movie", poster: null, year: null, tmdb_score: null },
            { kind: "person", id: 33, name: "Ada", portrait: "/ada.jpg" },
        ],
        has_more: false,
        offline: false,
    });
    const { wrapper } = await open("/search?q=Test");
    expect(wrapper.findAll("h2").map((h) => h.text())).toEqual([
        "discovery.local",
        "discovery.people",
        "discovery.remote",
    ]);
    const row = wrapper.get("section .snap-x");
    expect(row.get('a[href="/people/33"] img').attributes("src")).toBe("/ada.jpg");
    expect(row.findAll("a")).toHaveLength(1);
    expect(wrapper.find('.grid > a[href^="/people/"]').exists()).toBe(false);
    expect(wrapper.find('.grid > a[href^="/discovery/movie/33"]').exists()).toBe(true);
});

it("loads more people from the horizontal row when there are no titles", async () => {
    const scroll = trackScroll();
    const person = { kind: "person" as const, id: 1, name: "Ada", portrait: null };
    vi.mocked(reader.discover)
        .mockResolvedValueOnce({ results: [person], has_more: true, offline: false })
        .mockResolvedValueOnce({
            results: [person, { ...person, id: 2, name: "Anna" }],
            has_more: false,
            offline: false,
        });
    const { wrapper } = await open("/search?q=A");
    expect(wrapper.text()).not.toContain("discovery.remote");
    scroll();
    await flushPromises();
    expect(wrapper.findAll(".snap-x a")).toHaveLength(2);
});

it("searches directly from the header and clears the results without adding history entries", async () => {
    vi.useFakeTimers();
    const { router, wrapper } = await open("/search?q=Example");
    const input = wrapper.get("#inline-search-input");
    await input.setValue("Keanu Reeves");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(350);
    expect(wrapper.get("h1").text()).toBe("Results for “Keanu Reeves”");
    expect(reader.discover).toHaveBeenCalledTimes(2);
    expect(items.list).toHaveBeenCalledTimes(2);
    await input.setValue("");
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/search");
    expect(wrapper.get("h1").text()).not.toContain("Keanu");
    expect(reader.discover).toHaveBeenCalledTimes(2);
});

it("applies release sorting to both watchlist grids and resets the page when reversing", async () => {
    const { wrapper, router } = await open("/watchlist?page=2&sort=release");
    expect(watchlist.page).toHaveBeenCalledWith(48, 48, "release", expect.any(AbortSignal));
    await wrapper.get('button[aria-haspopup="menu"]').trigger("click");
    await wrapper.get('[role="menuitemradio"][aria-checked="true"]').trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({ sort: "release_asc" });
    expect(watchlist.page).toHaveBeenLastCalledWith(0, 48, "release_asc", expect.any(AbortSignal));
});

it("waits for the local section before revealing faster remote matches", async () => {
    let finish!: (cards: Awaited<ReturnType<typeof items.list>>) => void;
    vi.mocked(items.list).mockReturnValueOnce(
        new Promise((resolve) => {
            finish = resolve;
        }),
    );
    vi.mocked(reader.discover).mockResolvedValueOnce({
        results: [{ kind: "person", id: 33, name: "Ada", portrait: null }],
        has_more: false,
        offline: false,
    });
    const { wrapper } = await open("/search?q=Ada");
    expect(reader.discover).toHaveBeenCalledOnce();
    expect(wrapper.find("main [role=status] .poster-grid").exists()).toBe(true);
    expect(wrapper.find('a[href="/people/33"]').exists()).toBe(false);
    finish([{ id: 8, ...localMovie, title: "Ada film" }] as never);
    await flushPromises();
    expect(wrapper.findAll("h2").map((h) => h.text())).toEqual(["discovery.local", "discovery.people"]);
    expect(wrapper.find("main [role=status] .poster-grid").exists()).toBe(false);
});
