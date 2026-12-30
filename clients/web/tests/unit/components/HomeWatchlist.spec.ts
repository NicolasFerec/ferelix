import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { items, libraries, watchlist } from "@/api/client";
import { useUser } from "@/composables/useUser";
import { account } from "@/services/accounts";
import HomeView from "@/views/HomeView.vue";

vi.mock("@/services/accounts", () => ({ account: vi.fn(() => null) }));
vi.mock("@/api/client", () => ({
    libraries: { getHomepageRows: vi.fn(async () => []) },
    items: {
        artworkUrl: () => null,
        get: vi.fn(async () => ({ kind: "movie" })),
        resume: vi.fn(async () => []),
        nextUp: vi.fn(async () => []),
    },
    watchlist: { list: async () => [], followed: vi.fn() },
}));

it("only shows the Watchlist row once a followed title is available", async () => {
    const title = { kind: "movie" as const, tmdb_id: 42, title: "Test", year: 2000, poster: null };
    for (const item_id of [null, 15]) {
        vi.mocked(watchlist.followed).mockResolvedValue({
            titles: [
                {
                    ...title,
                    item_id,
                    new_arrival: !!item_id,
                    item: item_id
                        ? {
                              id: item_id,
                              kind: "series",
                              title: "Available",
                              availability: "available",
                              watched: false,
                              watched_episode_count: 0,
                              state_revision: 0,
                              position_seconds: 0,
                              progress_percent: 0,
                              resume_active: false,
                              hierarchy_complete: true,
                              metadata_status: "ready",
                          }
                        : null,
                },
            ],
            arrivals: Number(!!item_id),
            has_more: false,
        });
        const view = mount(HomeView, {
            global: { stubs: { MenuBar: true, RouterLink: true, FollowedTitleCard: true } },
        });
        await flushPromises();
        expect(watchlist.followed).toHaveBeenCalledWith(0, 12, expect.any(AbortSignal), { availableOnly: true });
        expect(view.find("section").exists()).toBe(!!item_id);
        expect(view.find("followed-title-card-stub").exists()).toBe(!!item_id);
        view.unmount();
    }
});

it("links the recently added heading to the source library with its availability filter", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    vi.mocked(libraries.getHomepageRows).mockResolvedValueOnce([
        {
            playlist_id: 1,
            library_id: 4,
            library_name: "Films",
            name: "Recently Added",
            display_name: "Recently Added",
            items: [{ id: 5, title: "Test" } as never],
            browse: { catalogue: { available_titles: true }, sort: "added", limit: 20 },
        },
    ]);
    vi.mocked(watchlist.followed).mockResolvedValueOnce({ titles: [], arrivals: 0, has_more: false });
    const view = mount(HomeView, { global: { stubs: { MenuBar: true, RouterLink: true, MediaRow: true } } });
    await flushPromises();
    vi.unstubAllGlobals();
    expect(items.get).not.toHaveBeenCalled();
    expect(view.getComponent({ name: "MediaRow" }).props("titleTo")).toMatchObject({
        path: "/library/4",
        query: { tab: "library", available: "true", sort: "added" },
    });
    view.unmount();
});

it("keeps the home shuffle until a new visit and opens the returned row order", async () => {
    const rows = vi.mocked(libraries.getHomepageRows);
    rows.mockClear();
    rows.mockResolvedValue([
        {
            playlist_id: 7,
            library_id: 4,
            library_name: "Films",
            name: "Mix",
            display_name: "Mix",
            items: [{ id: 5, title: "Test" } as never],
            browse: { catalogue: { available_titles: true }, sort: "random", limit: 20 },
            shuffle_seed: 123,
        },
    ]);
    vi.mocked(watchlist.followed).mockResolvedValue({ titles: [], arrivals: 0, has_more: false });
    const visit = () => mount(HomeView, { global: { stubs: { MenuBar: true, MediaRow: true } } });
    const view = visit();
    await flushPromises();
    const row = view.getComponent({ name: "MediaRow" });
    expect(row.props("titleTo")).toMatchObject({ query: { sort: "random", seed: 123 } });
    const seed = rows.mock.calls[0][1];
    expect(seed).toEqual(expect.any(Number));
    row.vm.$emit("changed");
    await flushPromises();
    expect(rows.mock.calls[1][1]).toBe(seed);
    view.unmount();
    const next = visit();
    await flushPromises();
    expect(rows.mock.calls[2][1]).not.toBe(seed);
    next.unmount();
    rows.mockResolvedValue([]);
});

it("hides empty home rows and removes the last row when it becomes empty", async () => {
    const empty = {
        playlist_id: 1,
        library_id: 4,
        library_name: "Films",
        name: "Empty",
        display_name: "Empty",
        items: [],
    };
    vi.mocked(libraries.getHomepageRows)
        .mockResolvedValueOnce([
            empty,
            { ...empty, playlist_id: 2, name: "Mix", display_name: "Mix", items: [{ id: 5 }] },
        ] as never)
        .mockResolvedValueOnce([empty] as never);
    vi.mocked(watchlist.followed).mockResolvedValue({ titles: [], arrivals: 0, has_more: false });
    const view = mount(HomeView, { global: { stubs: { MenuBar: true, MediaRow: true } } });
    await flushPromises();
    expect(view.findAllComponents({ name: "MediaRow" })).toHaveLength(1);
    const row = view.getComponent({ name: "MediaRow" });
    expect(row.props("displayName")).toBe("Mix");
    row.vm.$emit("changed");
    await flushPromises();
    expect(view.findComponent({ name: "MediaRow" }).exists()).toBe(false);
    view.unmount();
});

it("renders resume before slower recommendations and keeps the row mounted", async () => {
    let finish!: () => void;
    vi.mocked(libraries.getHomepageRows).mockImplementationOnce(
        () =>
            new Promise((resolve) => {
                finish = () => resolve([]);
            }),
    );
    const resume = vi.spyOn(items, "resume").mockResolvedValueOnce([{ id: 8, title: "Test" } as never]);
    vi.mocked(watchlist.followed).mockResolvedValue({ titles: [], arrivals: 0, has_more: false });
    const view = mount(HomeView, {
        global: {
            stubs: { MenuBar: true, MediaRow: true, RouterLink: true, LoadingSkeleton: true, FollowedTitleCard: true },
        },
    });
    await flushPromises();
    const first = view.getComponent({ name: "MediaRow" }).element;
    expect(view.find("loading-skeleton-stub").exists()).toBe(true);
    finish();
    await flushPromises();
    expect(view.getComponent({ name: "MediaRow" }).element).toBe(first);
    expect(view.find("loading-skeleton-stub").exists()).toBe(false);
    view.unmount();
    resume.mockRestore();
});

it("opens poster actions from Continue Watching on the homepage", async () => {
    vi.mocked(libraries.getHomepageRows).mockResolvedValueOnce([]);
    vi.mocked(watchlist.followed).mockResolvedValueOnce({ titles: [], arrivals: 0, has_more: false });
    const resume = vi.spyOn(items, "resume").mockResolvedValueOnce([
        {
            id: 8,
            title: "Test",
            kind: "movie",
            availability: "available",
            watched: false,
            state_revision: 0,
        } as never,
    ]);
    const view = mount(HomeView, { global: { stubs: { MenuBar: true, RouterLink: true } } });
    await flushPromises();
    await view.get(".watch-state-trigger").trigger("click");
    await flushPromises();
    expect(document.querySelector(".watch-state-action")).not.toBeNull();
    view.unmount();
    resume.mockRestore();
});

it("offers setup actions only to administrators on an empty server", async () => {
    const { updateUser, clearUser } = useUser();
    vi.mocked(libraries.getHomepageRows).mockResolvedValueOnce([]);
    vi.mocked(watchlist.followed).mockResolvedValueOnce({ titles: [], arrivals: 0, has_more: false });
    const view = mount(HomeView, { global: { stubs: { MenuBar: true, RouterLink: true } } });
    try {
        await flushPromises();
        expect(view.find('[to="/dashboard/users#create"]').exists()).toBe(false);
        updateUser({ is_admin: true });
        await flushPromises();
        expect(view.find('[to="/dashboard/users#create"]').exists()).toBe(true);
        expect(view.find('[to="/dashboard/libraries#create"]').exists()).toBe(true);
        expect(view.find('[to="/tv"]').exists()).toBe(true);
    } finally {
        clearUser();
        view.unmount();
    }
});

it("merges resume items and next episodes without including sequels or duplicating active series", async () => {
    const movie = { id: 1, kind: "movie", resume_active: true };
    const active = { id: 2, kind: "episode", series_id: 8, resume_active: true };
    const next = { id: 3, kind: "episode", series_id: 9 };
    vi.mocked(items.resume).mockResolvedValueOnce([movie, active] as never);
    vi.mocked(items.nextUp).mockResolvedValueOnce([
        { id: 4, kind: "movie" },
        { id: 5, kind: "episode", series_id: 8 },
        next,
    ] as never);
    vi.mocked(watchlist.followed).mockResolvedValueOnce({ titles: [], arrivals: 0, has_more: false });
    const view = mount(HomeView, { global: { stubs: { MenuBar: true, MediaRow: true } } });
    await flushPromises();
    const rows = view.findAllComponents({ name: "MediaRow" });
    expect(rows).toHaveLength(1);
    expect(rows[0]?.props()).toMatchObject({ displayName: "home.continueWatching", items: [movie, active, next] });
    expect(items.nextUp).toHaveBeenCalledWith(24, expect.any(AbortSignal), true);
    view.unmount();
});

it("keeps recommendations below pending personal rows and restores all rows only for the same session", async () => {
    const select = (session_id: string) => vi.mocked(account).mockReturnValue({ session_id } as never);
    const visit = () =>
        mount(HomeView, {
            global: {
                stubs: {
                    MenuBar: true,
                    MediaRow: true,
                    RouterLink: true,
                    LoadingSkeleton: true,
                    FollowedTitleCard: true,
                },
            },
        });
    const frame = document.body.appendChild(document.createElement("iframe"));
    vi.stubGlobal("sessionStorage", frame.contentWindow?.sessionStorage);
    select("home-a");
    try {
        const pending = Promise.withResolvers<never[]>();
        vi.mocked(items.nextUp).mockReturnValueOnce(pending.promise);
        vi.mocked(libraries.getHomepageRows).mockResolvedValueOnce([
            { playlist_id: 1, library_id: 1, name: "Action", display_name: "Action", items: [{ id: 1 }] } as never,
        ]);
        vi.mocked(watchlist.followed).mockResolvedValueOnce({
            titles: [{ title: "Saved", kind: "movie", tmdb_id: 5, item: { availability: "available" } } as never],
            arrivals: 0,
            has_more: false,
        });
        const first = visit();
        await flushPromises();
        expect(first.findComponent({ name: "MediaRow" }).exists()).toBe(false);
        expect(first.find("loading-skeleton-stub").exists()).toBe(true);
        pending.resolve([{ id: 8, kind: "episode", series_id: 7 } as never]);
        await flushPromises();
        first.unmount();

        const refresh = Promise.withResolvers<never[]>();
        vi.mocked(libraries.getHomepageRows).mockReturnValueOnce(refresh.promise);
        const back = visit();
        expect(back.findAllComponents({ name: "MediaRow" }).map((row) => row.props("displayName"))).toEqual([
            "home.continueWatching",
            "Action",
        ]);
        expect(back.find("followed-title-card-stub").exists()).toBe(true);
        expect(back.find("loading-skeleton-stub").exists()).toBe(false);
        back.unmount();

        select("home-b");
        const other = visit();
        expect(other.findComponent({ name: "MediaRow" }).exists()).toBe(false);
        expect(other.find("loading-skeleton-stub").exists()).toBe(true);
        refresh.resolve([]);
        await flushPromises();
        other.unmount();
    } finally {
        vi.mocked(account).mockReturnValue(null);
        frame.remove();
        vi.unstubAllGlobals();
    }
});
