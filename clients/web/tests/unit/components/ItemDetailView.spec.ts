import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { effectScope, nextTick, ref } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";
import { activity, items, media, type User } from "@/api/client";
import DropdownSelect from "@/components/DropdownSelect.vue";
import { useActivityConnection } from "@/composables/useActivity";
import ItemDetailView from "@/views/ItemDetailView.vue";

vi.mock("@/api/client", () => ({
    activity: { connect: vi.fn() },
    media: { getMediaFile: vi.fn() },
    items: {
        seasonEpisode: vi.fn(),
        get: vi.fn(),
        list: vi.fn(),
        continuation: vi.fn(),
        artworkUrl: (url?: string) => url || null,
    },
}));
const access = vi.hoisted(() => ({ admin: false }));
vi.mock("@/composables/useUser", () => ({ useUser: () => ({ isAdmin: access.admin }) }));
let wrapper: VueWrapper | undefined;
const series = {
    id: 1,
    kind: "series",
    title: "Full series",
    genres: [],
    credits: [],
    availability: "available",
    hierarchy_complete: true,
    in_watchlist: false,
    state_revision: 0,
    watched: false,
};
beforeEach(() => {
    vi.resetAllMocks();
    access.admin = false;
    vi.mocked(items.get).mockResolvedValue(series as never);
    vi.mocked(items.list).mockImplementation(async (options) =>
        options.kind === "season" ? ([{ id: 10, kind: "season", title: "Season one", season_number: 1 }] as never) : [],
    );
    vi.mocked(items.continuation).mockResolvedValue({
        status: "missing",
        item: { id: 12, title: "Missing second episode" },
        media_file_id: null,
        position_seconds: 0,
    } as never);
});
afterEach(() => wrapper?.unmount());
async function open(path = "/items/1", realCards = false) {
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [
            { path: "/seasons/:id/episodes/:number", name: "remote-episode", component: ItemDetailView },
            { path: "/discovery/:kind/:id", name: "remote-detail", component: { template: "<div/>" } },
            { path: "/items/:id", name: "item-detail", component: ItemDetailView },
            { path: "/people/:id", name: "person", component: { template: "<div/>" } },
            { path: "/player/:id", name: "player", component: { template: "<div/>" } },
            { path: "/media/:id", name: "media-detail", component: { template: "<div/>" } },
        ],
    });
    await router.push(path);
    const view = mount(ItemDetailView, {
        global: {
            plugins: [router],
            stubs: {
                MenuBar: true,
                MetadataEditor: {
                    emits: ["saved", "close"],
                    template: `<button class="editor-save" @click="$emit('saved')">Save editor</button>`,
                },
                WatchStateMenu: true,
                WatchlistButton: true,
                ItemCardView: realCards
                    ? false
                    : { props: ["item"], template: "<p>{{ item.title }} {{ item.availability }}</p>" },
            },
        },
    });
    wrapper = view;
    await flushPromises();
    return { view, router };
}
it.each([
    ["/series.jpg", "/series.jpg", "aspect-2/3"],
    [null, "/still.jpg", "aspect-video"],
])("uses the series poster when available (%s)", async (poster, expected, aspect) => {
    vi.mocked(items.get).mockResolvedValueOnce({
        ...series,
        kind: "episode",
        title: "Pilot",
        poster_url: "/still.jpg",
        series_preview: { title: "Full series", poster_url: poster },
    } as never);
    const { view } = await open();
    const image = view.get(".detail-poster img");
    expect(image.attributes("src")).toBe(expected);
    expect(image.element.parentElement?.classList.contains(aspect)).toBe(true);
});

it.each([true, false])("shows episode poster progress only for active resumes (active=%s)", async (active) => {
    vi.mocked(items.get).mockResolvedValueOnce({
        ...series,
        kind: "episode",
        playable_file_id: 22,
        resume_active: active,
        progress_percent: 36.5,
    } as never);
    const { view } = await open();
    const bar = view.find('[role="progressbar"]');
    expect(bar.exists()).toBe(active);
    if (active) {
        expect(bar.attributes("aria-valuenow")).toBe("37");
        expect(bar.get("div").attributes("style")).toContain("36.5%");
    }
});

it.each(["movie", "episode"])("shows a disabled play replacement for a missing %s", async (kind) => {
    vi.mocked(items.get).mockResolvedValue({
        ...series,
        kind,
        availability: "missing",
        playable_file_id: null,
    } as never);
    const { view } = await open();
    const button = view.get("button.button-primary");
    expect(button.text()).toBe("Unavailable");
    expect(button.attributes("disabled")).toBeDefined();
    expect(view.find('a[href^="/player/"]').exists()).toBe(false);
    expect(view.text()).not.toContain("items.availability.missing");
});

it("shows missing episodes and refuses to skip an unavailable immediate continuation", async () => {
    vi.mocked(items.list).mockImplementation(async (options) =>
        options.kind === "season"
            ? ([{ id: 10, kind: "season", title: "Season one", season_number: 1 }] as never)
            : ([
                  {
                      id: 11,
                      title: "First episode",
                      kind: "episode",
                      watched: false,
                      state_revision: 0,
                      availability: "available",
                  },
                  {
                      id: 12,
                      title: "Missing second episode",
                      kind: "episode",
                      watched: false,
                      state_revision: 0,
                      availability: "missing",
                  },
              ] as never),
    );
    const { view } = await open();
    expect(view.text()).toContain("Missing second episode");
    expect(view.text()).toContain("items.continuation.missing");
    expect(view.find('a[href^="/player/"]').exists()).toBe(false);
    expect(items.list).toHaveBeenCalledWith(
        { parent_id: 10, kind: "episode", skip: 0, limit: 49 },
        expect.any(AbortSignal),
    );
});
it("paginates episodes without requiring the complete series in memory", async () => {
    vi.mocked(items.list).mockImplementation(async (options) =>
        options.kind === "season"
            ? ([{ id: 10, kind: "season", title: "Season one", season_number: 1 }] as never)
            : (Array.from({ length: 49 }, (_, i) => ({
                  id: i + 49,
                  kind: "episode",
                  watched: false,
                  state_revision: 0,
                  title: `Episode ${i + 49}`,
                  availability: "available",
              })) as never),
    );
    const { view } = await open("/items/1?page=2");
    expect(view.text()).toContain("Episode 96");
    expect(view.text()).not.toContain("Episode 97");
    expect(view.find('a[href*="page=3"]').exists()).toBe(true);
    expect(items.list).toHaveBeenCalledWith(
        { parent_id: 10, kind: "episode", skip: 48, limit: 49 },
        expect.any(AbortSignal),
    );
});
it("ignores late season results when navigating to another series", async () => {
    let complete: (value: never) => void = () => {};
    vi.mocked(items.list).mockReturnValueOnce(
        new Promise((resolve) => {
            complete = resolve;
        }),
    );
    const { view, router } = await open();
    vi.mocked(items.get).mockResolvedValue({ ...series, id: 2, title: "New series" } as never);
    await router.push("/items/2");
    await flushPromises();
    complete([{ id: 99, kind: "season", title: "Obsolete season", season_number: 1 }] as never);
    await flushPromises();
    expect(view.text()).toContain("New series");
    expect(view.text()).not.toContain("Obsolete season");
});
it("uses the physical continuation position in the play link", async () => {
    vi.mocked(items.continuation).mockResolvedValue({
        status: "ready",
        item: { id: 12, playable_file_id: 22, resume_active: true },
        media_file_id: 22,
        position_seconds: 1260,
    } as never);
    const { view } = await open();
    const href = view.get('a[href^="/player/22"]').attributes("href");
    expect(href).toContain("item=12");
    expect(href).toContain("position=1260");
});

it("keeps the editor mounted while refreshing the detail after a save", async () => {
    access.admin = true;
    const { view } = await open();
    const edit = view.findAll("button").find((button) => button.attributes("aria-label") === "metadata.edit");
    if (!edit) throw new Error("Editor button missing");
    await edit.trigger("click");
    await flushPromises();
    vi.mocked(items.get).mockReturnValue(new Promise(() => {}));
    await view.get(".editor-save").trigger("click");
    await flushPromises();
    expect(view.find(".editor-save").exists()).toBe(true);
    expect(view.text()).toContain("Full series");
});
it("restores the default season when browser history removes the season query", async () => {
    vi.mocked(items.list).mockImplementation(async (options) =>
        options.kind === "season"
            ? ([
                  { id: 10, kind: "season", title: "Season one", season_number: 1 },
                  { id: 20, kind: "season", title: "Season two", season_number: 2 },
              ] as never)
            : [],
    );
    const { router } = await open();
    await router.push("/items/1?season=20");
    await flushPromises();
    expect(items.list).toHaveBeenLastCalledWith(
        { parent_id: 20, kind: "episode", skip: 0, limit: 49 },
        expect.any(AbortSignal),
    );
    router.back();
    await flushPromises();
    expect(items.list).toHaveBeenLastCalledWith(
        { parent_id: 10, kind: "episode", skip: 0, limit: 49 },
        expect.any(AbortSignal),
    );
    expect(items.get).toHaveBeenCalledTimes(1);
    expect(vi.mocked(items.list).mock.calls.filter(([options]) => options.kind === "season")).toHaveLength(1);
});

it("shows playback options immediately and launches the chosen file with the selected tracks", async () => {
    vi.mocked(items.get).mockResolvedValue({
        ...series,
        id: 1,
        kind: "movie",
        availability: "available",
        playable_file_id: 42,
        position_seconds: 120,
    } as never);
    vi.mocked(media.getMediaFile).mockResolvedValue({
        id: 42,
        default_audio_stream_index: 2,
        default_subtitle_stream_index: 3,
        audio_tracks: [
            { stream_index: 2, codec: "aac" },
            { stream_index: 4, codec: "aac" },
        ],
        subtitle_tracks: [{ stream_index: 3, codec: "subrip" }],
    } as never);
    const { view } = await open();
    expect(view.find("details").exists()).toBe(false);
    expect(media.getMediaFile).toHaveBeenCalledTimes(1);
    expect(media.getMediaFile).toHaveBeenCalledWith(42, expect.any(AbortSignal));
    for (const kind of ["video", "audio", "subtitle"]) {
        expect(view.get(`label[for="${kind}-stream"] svg`).attributes("aria-hidden")).toBe("true");
    }
    const controls = view.findAllComponents(DropdownSelect);
    expect(controls[1].props("modelValue")).toBe(2);
    expect(controls[2].props("modelValue")).toBe(3);
    controls[1].vm.$emit("update:modelValue", 4);
    await flushPromises();
    controls[2].vm.$emit("update:modelValue", -1);
    await flushPromises();
    const href = view.get('a[href^="/player/42"]').attributes("href");
    const query = new URL(href, "http://localhost").searchParams;
    expect(Object.fromEntries(query)).toMatchObject({ item: "1", position: "120", audio: "4", subtitle: "-1" });
});

it("shows the TMDB logo and rounded score only for rated titles", async () => {
    vi.mocked(items.get).mockResolvedValueOnce({ ...series, tmdb_score: 8.267 } as never);
    const { view, router } = await open();
    const logo = view.get('img[alt="TMDB"]');
    expect(logo.attributes("src")).toMatch(/^data:image\/svg\+xml,/);
    expect(view.find('[role="tooltip"]').exists()).toBe(false);
    expect(logo.attributes("width")).toBe("32");
    expect(logo.element.parentElement?.textContent).toContain("83%");
    await router.push("/items/2");
    await flushPromises();
    expect(view.find('img[alt="TMDB"]').exists()).toBe(false);
});

it.each([
    [1, "1 rating"],
    [999, "999 ratings"],
    [29529, "29.5K ratings"],
    [1250000, "1.3M ratings"],
] as const)("describes the score with a compact tooltip for %i votes", async (tmdb_vote_count, expected) => {
    vi.mocked(items.get).mockResolvedValueOnce({ ...series, tmdb_score: 8.267, tmdb_vote_count } as never);
    const { view } = await open();
    const tooltip = view.get('[role="tooltip"]');
    expect(tooltip.text()).toBe(expected);
    const score = view.get('img[alt="TMDB"]').element.parentElement;
    expect(score?.getAttribute("aria-describedby")).toBe(tooltip.attributes("id"));
    expect(score?.tabIndex).toBe(0);
});

it("groups the TMDB score and personal stars on a separate row below the media details", async () => {
    vi.mocked(items.get).mockResolvedValueOnce({
        ...series,
        kind: "movie",
        duration_seconds: 8160,
        year: 1999,
        age_rating: "TP",
        metadata_locale: "fr-FR",
        tmdb_score: 8.267,
        genres: [{ name: "Action" }, {}, { name: "Science-Fiction" }],
    } as never);
    const { view } = await open();
    const score = view.get('img[alt="TMDB"]').element.parentElement;
    const ratings = score?.parentElement;
    expect(Array.from(ratings?.previousElementSibling?.children ?? [], (child) => child.textContent)).toEqual([
        "TP",
        "1999",
        "2h16",
        "Action, Science-Fiction",
    ]);
    expect(ratings?.firstElementChild?.textContent).toBe("83%");
    expect(ratings?.querySelector("fieldset")).toBeTruthy();
});

it("places the tagline directly between the actions and synopsis", async () => {
    vi.mocked(items.get).mockResolvedValueOnce({
        ...series,
        kind: "movie",
        availability: "available",
        playable_file_id: 42,
        tagline: "Believe the unbelievable.",
        overview: "A hacker discovers the truth.",
    } as never);
    const { view } = await open();
    const actions = view.get('a.button-primary[href^="/player/42"]').element.parentElement;
    const tagline = actions?.nextElementSibling;
    expect(tagline?.textContent).toBe("Believe the unbelievable.");
    expect(tagline?.nextElementSibling?.textContent).toBe("A hacker discovers the truth.");
});

it("shows only the first collection below the cast and links its heading to the full collection", async () => {
    vi.mocked(items.get).mockResolvedValueOnce({
        ...series,
        kind: "movie",
        title: "Matrix",
        credits: [{ name: "Keanu Reeves", group: "cast" }],
        collections: [
            { id: 5, title: "Matrix - Saga" },
            { id: 8, title: "Other collection" },
        ],
    } as never);
    vi.mocked(items.list).mockResolvedValueOnce([
        { id: 1, title: "Matrix", kind: "movie", watched: false, state_revision: 0, availability: "available" },
        {
            id: 2,
            title: "Matrix Reloaded",
            kind: "movie",
            watched: false,
            state_revision: 0,
            availability: "available",
        },
    ] as never);
    const { view, router } = await open("/items/1", true);
    expect(items.list).toHaveBeenCalledTimes(1);
    expect(items.list).toHaveBeenCalledWith({ collection_id: 5, limit: 24 }, expect.any(AbortSignal));
    expect(view.findAll("h2").map((heading) => heading.text())).toEqual(["metadata.cast", "Matrix - Saga"]);
    expect(view.findAll('a[href^="/items/5"]')).toHaveLength(1);
    expect(view.get("h2 a").attributes("href")).toMatch(/^\/items\/5\?/);
    const row = view.get('section[aria-label="Matrix - Saga"]');
    expect(row.text()).toContain("Matrix Reloaded");
    expect(row.get('a[href^="/items/1"]').attributes("href")).toBe("/items/1");
    expect(view.text()).not.toContain("Other collection");
    await router.push("/items/2");
    await flushPromises();
    expect(view.text()).not.toContain("Matrix - Saga");
});

it.each(["movie", "collection", "series"])("shows the %s title without a type label", async (kind) => {
    vi.mocked(items.get).mockResolvedValueOnce({ ...series, kind, title: "Matrix" } as never);
    const { view } = await open();
    expect(view.get("h1").text()).toBe("Matrix");
    expect(view.text()).not.toContain(`items.kind.${kind}`);
    expect(view.findComponent({ name: "StarRating" }).exists()).toBe(kind !== "collection");
});

it("updates the movie and its poster badge when a refresh completes without resetting track choices", async () => {
    vi.useFakeTimers();
    const scope = effectScope();
    try {
        const socket = { close: vi.fn() } as unknown as WebSocket;
        vi.mocked(activity.connect).mockReturnValue(socket);
        scope.run(() => useActivityConnection(ref({ id: 1 } as User)));
        async function send(revision: number, item_ids: number[]) {
            socket.onmessage?.(
                new MessageEvent("message", {
                    data: JSON.stringify({ revision, manual_revision: revision, item_ids, file_ids: [], tasks: [] }),
                }),
            );
            await nextTick();
        }
        await send(0, []);
        const movie = { ...series, kind: "movie", title: "Before", availability: "available", playable_file_id: 42 };
        vi.mocked(items.get)
            .mockResolvedValueOnce(movie as never)
            .mockResolvedValueOnce({ ...movie, title: "After", overview: "Fresh synopsis" } as never);
        vi.mocked(media.getMediaFile).mockResolvedValue({
            id: 42,
            audio_tracks: [
                { stream_index: 1, codec: "aac" },
                { stream_index: 2, codec: "aac" },
            ],
        } as never);
        const { view } = await open();
        view.findAllComponents(DropdownSelect)[1].vm.$emit("update:modelValue", 2);
        await send(0, [1]);
        expect(view.text()).toContain("activity.analysing");
        await send(1, []);
        await vi.advanceTimersByTimeAsync(100);
        await flushPromises();
        expect(view.get("h1").text()).toBe("After");
        expect(view.text()).toContain("Fresh synopsis");
        expect(view.text()).not.toContain("activity.analysing");
        expect(view.get('a.button-primary[href^="/player/42"]').attributes("href")).toContain("audio=2");
    } finally {
        scope.stop();
        vi.useRealTimers();
    }
});

it("links each director separately even with a shared surname and links the cast", async () => {
    vi.mocked(items.get).mockResolvedValueOnce({
        ...series,
        kind: "movie",
        credits: [
            { source: "tmdb", id: 11, name: "Lana Wachowski", group: "crew", role: "Director" },
            { source: "tmdb", id: 12, name: "Lilly Wachowski", group: "crew", role: "Director" },
            { source: "tmdb", id: 13, name: "Keanu Reeves", group: "cast", role: "Neo" },
        ],
    } as never);
    const { view } = await open();
    expect(view.text()).toContain("Directed by Lana and Lilly Wachowski");
    expect(view.get('a[href="/people/11"]').attributes("aria-label")).toBe("Lana Wachowski");
    expect(view.get('a[href="/people/12"]').attributes("aria-label")).toBe("Lilly Wachowski");
    expect(view.get('a[href="/people/13"]').text()).toContain("Keanu Reeves");
});

it.each([
    [0, false, "mediaDetail.play"],
    [1, false, "items.continue"],
    [0, true, "mediaDetail.resume"],
    [1, true, "mediaDetail.resume"],
] as const)("labels playback with %i watched episodes and resume=%s", async (count, resume, label) => {
    vi.mocked(items.get).mockResolvedValueOnce({ ...series, watched_episode_count: count } as never);
    vi.mocked(items.continuation).mockResolvedValue({
        status: "ready",
        item: {
            id: 12,
            kind: "episode",
            title: "Pilot",
            playable_file_id: 22,
            resume_active: resume,
            season_number: 1,
            episode_number: 1,
        },
        media_file_id: 22,
        position_seconds: resume ? 90 : 0,
    } as never);
    const { view } = await open();
    expect(view.get('a.button-primary[href^="/player/22"]').text()).toBe(resume ? label + " 1:30" : label);
    const restart = view.find('a.button-icon[href^="/player/22"]');
    expect(restart.exists()).toBe(resume);
    if (resume) {
        expect(restart.attributes("href")).toContain("position=0");
        expect(restart.attributes("aria-label")).toBe("mediaDetail.restart");
        expect(restart.attributes("title")).toBe("mediaDetail.restart");
        expect(restart.text()).toBe("");
        expect(restart.find('svg[aria-hidden="true"]').exists()).toBe(true);
    }
    expect(view.get('a[href^="/items/12?"]').text()).toBe("items.seasonNumber · items.episodeLabel · Pilot");
});

it.each([
    ["series", "canceled", true],
    ["series", null, false],
    ["movie", "ended", false],
])("shows the poster banner only for a series with a known status (%s, %s)", async (kind, status, visible) => {
    vi.mocked(items.get).mockResolvedValueOnce({ ...series, kind, series_status: status } as never);
    const { view } = await open();
    expect(view.text().includes("items.seriesStatus.")).toBe(visible);
    if (visible) expect(view.text()).toContain("items.seriesStatus.canceled");
});

it("keeps admin actions on the series and only navigation in the season tabs", async () => {
    access.admin = true;
    const { view } = await open();
    const tabs = view.get('nav[aria-label="items.seasons"]');
    expect(tabs.get("a").text()).toBe("Season one");
    expect(tabs.find("button").exists()).toBe(false);
    expect(view.findAll('[aria-label="metadata.actions"]')).toHaveLength(1);
    expect(view.find('[aria-label="metadata.edit"]').exists()).toBe(true);
});

it.each([true, false])("opens the playback season unless the URL selects another (resume=%s)", async (resume) => {
    vi.mocked(items.list).mockImplementation(async (options) =>
        options.kind === "season"
            ? ([
                  { id: 10, kind: "season", title: "Season one", season_number: 1 },
                  { id: 20, kind: "season", title: "Season two", season_number: 2 },
              ] as never)
            : [],
    );
    vi.mocked(items.continuation).mockResolvedValue({
        status: "ready",
        item: {
            id: 21,
            parent_id: 20,
            kind: "episode",
            title: "Next",
            season_number: 2,
            episode_number: 5,
            playable_file_id: 22,
            resume_active: resume,
        },
        position_seconds: resume ? 90 : 0,
    } as never);
    const { view, router } = await open();
    const episodeRequests = () =>
        vi
            .mocked(items.list)
            .mock.calls.filter(([options]) => options.kind === "episode")
            .map(([options]) => options.parent_id);
    const selected = () => view.get('nav[aria-label="items.seasons"] a[aria-current="page"]').text();
    expect(selected()).toBe("Season two");
    expect(episodeRequests()).toEqual([20]);
    await router.push("/items/1?season=10");
    await flushPromises();
    expect(selected()).toBe("Season one");
    expect(view.get("a.button-primary").attributes("href")).toContain("item=21");
    router.back();
    await flushPromises();
    expect(selected()).toBe("Season two");
    expect(episodeRequests()).toEqual([20, 10, 20]);
});

it("honors a direct season link before fetching a continuation season outside the first page", async () => {
    vi.mocked(items.get).mockImplementation(
        async (id) =>
            (id === 51
                ? { id, parent_id: 1, kind: "season", title: "Later season", season_number: 51 }
                : series) as never,
    );
    vi.mocked(items.continuation).mockResolvedValue({
        status: "ready",
        item: { id: 52, kind: "episode", parent_id: 51, season_number: 51, playable_file_id: 22 },
    } as never);
    const { view, router } = await open("/items/1?season=10");
    expect(items.get).toHaveBeenCalledTimes(1);
    expect(items.list).toHaveBeenLastCalledWith(expect.objectContaining({ parent_id: 10 }), expect.any(AbortSignal));
    await router.push("/items/1");
    await flushPromises();
    expect(view.get('nav[aria-label="items.seasons"] a[aria-current="page"]').text()).toBe("Later season");
    expect(items.list).toHaveBeenLastCalledWith(expect.objectContaining({ parent_id: 51 }), expect.any(AbortSignal));
});

it("shows only the episode label and runtime in the selected season while keeping the series score", async () => {
    vi.mocked(items.get).mockResolvedValueOnce({ ...series, tmdb_score: 7.4 } as never);
    vi.mocked(items.list)
        .mockResolvedValueOnce([{ id: 10, kind: "season", title: "Season one", season_number: 1 }] as never)
        .mockResolvedValueOnce([
            {
                id: 11,
                kind: "episode",
                title: "Pilot",
                season_number: 1,
                episode_number: 1,
                watched: false,
                state_revision: 0,
                availability: "available",
                duration_seconds: 2580,
                release_date: "2017-12-06",
                tmdb_score: 7.6,
            },
        ] as never);
    const { view } = await open("/items/1", true);
    const card = view.get(".episode-grid .item-card");
    expect(card.text()).toContain("items.episodeLabel");
    expect(card.text()).toContain("43m");
    expect(card.get("time").attributes("datetime")).toBe("2017-12-06");
    expect(card.find('img[alt="TMDB"]').exists()).toBe(false);
    expect(view.text()).toContain("74%");
});

it("opens a remote episode without local metadata or viewing controls", async () => {
    access.admin = true;
    vi.mocked(items.seasonEpisode).mockResolvedValue({
        ...series,
        id: -4,
        parent_id: 10,
        series_id: 1,
        season_number: 1,
        episode_number: 3,
        kind: "episode",
        title: "Finale",
        availability: "missing",
        remote: true,
    } as never);
    const { view } = await open("/seasons/10/episodes/3");
    expect(items.seasonEpisode).toHaveBeenCalledWith(10, 3, expect.any(AbortSignal));
    expect(items.get).not.toHaveBeenCalled();
    expect(view.text()).toContain("Finale");
    expect(view.get("button[disabled]").text()).toBe("Unavailable");
    expect(view.find("watch-state-menu-stub").exists()).toBe(false);
    expect(view.findComponent({ name: "StarRating" }).exists()).toBe(false);
    expect(view.findComponent({ name: "ItemMetadataActions" }).exists()).toBe(false);
    expect(view.find('[aria-label="metadata.edit"]').exists()).toBe(false);
});

it("links a missing saga member to discovery without exposing selection or editing", async () => {
    vi.mocked(items.get).mockResolvedValue({ ...series, kind: "collection" } as never);
    vi.mocked(items.list).mockResolvedValue([
        {
            kind: "movie",
            id: -603,
            title: "Matrix",
            remote: true,
            remote_movie_id: 603,
            availability: "missing",
        },
    ] as never);
    const { view } = await open("/items/1", true);
    const card = view.get(".item-card");
    expect(card.get("a").attributes("href")).toContain("/discovery/movie/603");
    expect(card.find("watch-state-menu-stub").exists()).toBe(false);
    expect(view.find(".poster-select").exists()).toBe(false);
});

it.each([
    [0, false, "mediaDetail.play"],
    [1, false, "items.continue"],
    [1, true, "mediaDetail.resume"],
] as const)(
    "uses the collection's next movie for tracks and playback (%i watched, resume=%s)",
    async (count, resume, label) => {
        vi.mocked(items.get).mockResolvedValueOnce({
            ...series,
            kind: "collection",
            watched_member_count: count,
        } as never);
        vi.mocked(items.continuation).mockResolvedValue({
            status: "ready",
            item: { id: 12, kind: "movie", title: "Matrix", playable_file_id: 22, resume_active: resume },
            media_file_id: 22,
            position_seconds: resume ? 1260 : 0,
        } as never);
        vi.mocked(media.getMediaFile).mockResolvedValue({
            id: 22,
            video_tracks: [],
            audio_tracks: [],
            subtitle_tracks: [],
        } as never);
        const { view } = await open();
        expect(items.continuation).toHaveBeenCalledWith(1, "continue", expect.any(AbortSignal));
        expect(media.getMediaFile).toHaveBeenCalledWith(22, expect.any(AbortSignal));
        expect(view.get('section[aria-label="items.playbackOptions"] a').text()).toBe("Matrix");
        const button = view.get("a.button-primary");
        expect(button.text()).toBe(resume ? label + " 21:00" : label);
        expect(button.attributes("href")).toContain("/player/22?");
        expect(button.attributes("href")).toContain("item=12");
        expect(button.attributes("href")).toContain("position=" + (resume ? 1260 : 0));
        expect(view.findAll('a[href^="/player/22"]')).toHaveLength(resume ? 3 : 2);
    },
);

it("blocks a collection on a missing movie without offering the next available one", async () => {
    vi.mocked(items.get).mockResolvedValueOnce({ ...series, kind: "collection" } as never);
    vi.mocked(items.continuation).mockResolvedValue({
        status: "missing",
        item: { title: "Matrix Reloaded", kind: "movie", remote: true },
    } as never);
    const { view } = await open();
    expect(view.text()).toContain("items.collectionContinuation.missing");
    expect(view.text()).toContain("Matrix Reloaded");
    expect(view.get("button[disabled]").text()).toBe("Unavailable");
    expect(view.find('a[href^="/player/"]').exists()).toBe(false);
    expect(media.getMediaFile).not.toHaveBeenCalled();
});

it("lists absolute episodes directly under the series without season tabs", async () => {
    vi.mocked(items.get).mockResolvedValue({ ...series, episode_layout: "direct" } as never);
    vi.mocked(items.list).mockImplementation(async ({ kind, parent_id }) =>
        kind === "episode" && parent_id === 1
            ? ([{ id: 8, kind, episode_number: 8, title: "Absolute eight", availability: "available" }] as never)
            : [],
    );
    const { view } = await open();
    expect(view.text()).toContain("Absolute eight");
    expect(view.find('a[href*="season="]').exists()).toBe(false);
});

it("keeps direct episodes reachable alongside explicitly numbered seasons", async () => {
    vi.mocked(items.get).mockResolvedValue({ ...series, episode_layout: "mixed" } as never);
    const { view } = await open();
    expect(view.text()).toContain("Season one");
    await view.get('a[href*="season=direct"]').trigger("click");
    await flushPromises();
    expect(items.list).toHaveBeenLastCalledWith(
        { parent_id: 1, kind: "episode", skip: 0, limit: 49 },
        expect.any(AbortSignal),
    );
});

it.each(["Épisode 1", "Episode 01"])("omits a repeated episode label on the series page (%s)", async (title) => {
    vi.mocked(items.get).mockResolvedValueOnce(series as never);
    vi.mocked(items.continuation).mockResolvedValue({
        status: "ready",
        item: { id: 12, kind: "episode", title, playable_file_id: 22, season_number: 1, episode_number: 1 },
        media_file_id: 22,
    } as never);
    const { view } = await open();
    expect(view.get('a[href^="/items/12?"]').text()).toBe("items.seasonNumber · items.episodeLabel");
});

it("prioritizes the poster and backdrop while keeping cast names visible", async () => {
    vi.mocked(items.get).mockResolvedValueOnce({
        ...series,
        kind: "movie",
        poster_url: "/poster",
        backdrop_url: "/background",
        credits: [{ name: "Ada", group: "cast", portrait_url: "/api/v1/items/1/portraits/photo" }],
    } as never);
    const { view } = await open();
    expect(view.get(".cast-member").text()).toContain("Ada");
    expect(view.find(".cast-member img").exists()).toBe(false);
    await view.get(".detail-poster img").trigger("load");
    expect(view.find(".cast-member img").exists()).toBe(false);
    await view.get('img[src="/background"]').trigger("error");
    expect(view.get(".cast-member img").attributes("fetchpriority")).toBe("low");
});
