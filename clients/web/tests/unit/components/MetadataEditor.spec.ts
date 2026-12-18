import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { metadata } from "@/api/client";
import MetadataEditor from "@/components/MetadataEditor.vue";

vi.mock("@/api/client", () => ({
    metadata: {
        get: vi.fn(),
        update: vi.fn(),
        providers: vi.fn(),
        search: vi.fn(),
        identify: vi.fn(),
        mapSeasons: vi.fn(),
        preview: vi.fn(),
        detach: vi.fn(),
        refresh: vi.fn(),
        uploadImage: vi.fn(),
        suggestions: vi.fn(),
        collectionSuggestions: vi.fn(),
        artworkOptions: vi.fn(),
        updateWithFiles: vi.fn(),
    },
}));
let wrapper: VueWrapper | undefined;
const item = {
    id: 1,
    kind: "movie",
    title: "Original",
    revision: 7,
    locked: false,
    locked_fields: ["overview"],
    metadata_locale: "fr-FR",
    metadata_status: "ready",
    aliases: [],
    genres: [{ name: "Drama" }],
    keywords: [],
    credits: [],
    studios: [],
    countries: [],
    provider_ids: { tmdb: "10" },
};
beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(metadata.get).mockResolvedValue(item as never);
    vi.mocked(metadata.providers).mockResolvedValue({
        tmdb_configured: true,
        metadata_dir: "/metadata",
    });
});
afterEach(() => wrapper?.unmount());
async function open(association = false) {
    const view = mount(MetadataEditor, {
        props: { itemId: 1, association },
        global: {
            stubs: {
                ModalDialog: { template: "<div><slot/><slot name='footer'/></div>" },
                RouterLink: { template: "<a><slot/></a>" },
            },
        },
    });
    wrapper = view;
    await flushPromises();
    return view;
}
it("submits only changed values with current revision and preserved locks", async () => {
    vi.mocked(metadata.update).mockResolvedValue({ ...item, title: "New" } as never);
    const view = await open();
    const lock = view.get("#metadata-title").element.parentElement?.previousElementSibling;
    expect(lock?.getAttribute("aria-pressed")).toBe("false");
    await view.get("#metadata-title").setValue("New");
    expect(lock?.getAttribute("aria-pressed")).toBe("true");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(metadata.update).toHaveBeenCalledWith(1, {
        expected_revision: 7,
        changes: { title: "New" },
        locked_fields: ["overview", "title"],
        locked: false,
    });
    expect(view.emitted("saved")).toHaveLength(1);
});
it("adds existing and free-form tags without duplicating names or dropping provider data", async () => {
    vi.mocked(metadata.get).mockResolvedValue({ ...item, genres: [{ name: "Drama", id: 12 }] } as never);
    vi.mocked(metadata.suggestions).mockResolvedValue(["Thriller"]);
    const view = await open();
    expect(view.text()).not.toContain("fr-FR");
    await view.get('[data-section="tags"]').trigger("click");
    const input = view.get("#metadata-genres");
    await input.trigger("focus");
    await input.setValue("Th");
    await vi.waitFor(() => expect(view.get('[role="option"]').text()).toBe("Thriller"));
    await input.trigger("keydown", { key: "ArrowDown" });
    await input.trigger("keydown", { key: "Enter" });
    for (const text of ["drama", "Noir"]) {
        await input.setValue(text);
        await input.trigger("keydown", { key: "Enter" });
    }
    await view.get("form").trigger("submit");
    expect(metadata.update).toHaveBeenCalledWith(
        1,
        expect.objectContaining({
            changes: { genres: [{ name: "Drama", id: 12 }, { name: "Thriller" }, { name: "Noir" }] },
            locked_fields: ["overview", "genres"],
        }),
    );
});
it("loads choices on demand, saves both images and the title with one revision", async () => {
    vi.mocked(metadata.artworkOptions).mockResolvedValue([
        { role: "poster", path: "/a.jpg", preview_url: "/a", language: "fr" },
        { role: "backdrop", path: "/b.jpg", preview_url: "/b", language: null },
    ]);
    const view = await open();
    await view.get("#metadata-title").setValue("New");
    expect(metadata.artworkOptions).not.toHaveBeenCalled();
    for (const role of ["poster", "backdrop"]) {
        await view.get(`[data-section="${role}"]`).trigger("click");
        await flushPromises();
        await view.get(`img[src="/${role === "poster" ? "a" : "b"}"]`).trigger("click");
    }
    expect(metadata.artworkOptions).toHaveBeenCalledTimes(1);
    expect(metadata.update).not.toHaveBeenCalled();
    vi.mocked(metadata.update).mockResolvedValue(item as never);
    await view.get("form").trigger("submit");
    expect(metadata.update).toHaveBeenCalledWith(1, {
        changes: { title: "New" },
        artwork: { poster: "/a.jpg", backdrop: "/b.jpg" },
        expected_revision: 7,
        locked: false,
        locked_fields: ["overview", "title", "poster", "backdrop"],
    });
});
it("preserves cast identifiers and portraits when editing directors", async () => {
    const actor = { name: "Actor", role: "Hero", group: "cast", id: 1, profile_path: "/actor.jpg" };
    vi.mocked(metadata.get).mockResolvedValue({ ...item, credits: [actor] } as never);
    const view = await open();
    expect(view.find('[data-section="cast"]').exists()).toBe(false);
    expect(view.find("#metadata-cast").exists()).toBe(false);
    await view.get('[data-section="tags"]').trigger("click");
    await view.get("#metadata-directors").setValue("Jane");
    await view.get("#metadata-directors").trigger("keydown", { key: "Enter" });
    await view.get("form").trigger("submit");
    expect(metadata.update).toHaveBeenCalledWith(
        1,
        expect.objectContaining({
            changes: { credits: [actor, expect.objectContaining({ name: "Jane", group: "director" })] },
        }),
    );
});
it("shows a revision conflict and never reports a successful save", async () => {
    vi.mocked(metadata.update).mockRejectedValue(Object.assign(new Error("changed"), { status: 409 }));
    const view = await open();
    await view.get("#metadata-title").setValue("New");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(view.get('[role="alert"]').text()).toContain("metadata.conflict");
    expect(view.emitted("saved")).toBeUndefined();
});
it("shows provider failure with retry instead of silently disabling search", async () => {
    vi.mocked(metadata.providers).mockRejectedValueOnce(new Error("offline"));
    const view = await open(true);
    expect(view.get('[role="alert"]').text()).toContain("metadata.providersFailed");
    await view.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(metadata.providers).toHaveBeenCalledTimes(2);
    expect(view.find('[role="alert"]').exists()).toBe(false);
});
it("aborts identification searches when the editor closes", async () => {
    vi.mocked(metadata.search).mockReturnValue(new Promise(() => {}));
    const view = await open(true);
    await view.get("#metadata-query").setValue("Title");
    await view.get("form").trigger("submit");
    expect(metadata.search).toHaveBeenCalledWith("Title", "movie", "fr-FR", "tmdb", expect.any(AbortSignal), undefined);
    view.unmount();
    wrapper = undefined;
    expect(vi.mocked(metadata.search).mock.calls[0][4]?.aborted).toBe(true);
});
it("keeps refresh and association out of the editor and hides episode-only fields for films", async () => {
    const view = await open();
    expect(view.find("#metadata-season_number").exists()).toBe(false);
    expect(view.find("#metadata-episode_number").exists()).toBe(false);
    expect(view.find("#metadata-query").exists()).toBe(false);
    expect(view.text()).not.toContain("metadata.refresh");
});
it("uses the returned revision without a follow-up GET after synchronous edits", async () => {
    const view = await open();
    vi.mocked(metadata.update).mockResolvedValue({
        ...item,
        title: "Updated",
        revision: 8,
        locked_fields: ["overview", "title"],
    } as never);
    vi.mocked(metadata.get).mockRejectedValue(new Error("GET unavailable"));
    await view.get("#metadata-title").setValue("Updated");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(metadata.get).toHaveBeenCalledTimes(1);
    expect(view.find('[role="alert"]').exists()).toBe(false);
    await view.get("#metadata-title").setValue("Again");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(metadata.update).toHaveBeenLastCalledWith(
        1,
        expect.objectContaining({ expected_revision: 8, changes: { title: "Again" } }),
    );
});
it("offers an explicit reload when a queued update cannot refresh its revision", async () => {
    const view = await open(true);
    vi.mocked(metadata.search).mockResolvedValue([{ provider: "tmdb", provider_id: "11", title: "Title" }] as never);
    await view.get("form").trigger("submit");
    await flushPromises();
    vi.mocked(metadata.identify).mockResolvedValue({ id: 9, status: "pending" } as never);
    vi.mocked(metadata.get).mockRejectedValueOnce(new Error("GET unavailable"));
    const identify = view.findAll("button").find((button) => button.text() === "metadata.identifyAction");
    if (!identify) throw new Error("Missing identify action");
    await identify.trigger("click");
    await flushPromises();
    expect(view.find('[role="status"]').exists()).toBe(false);
    expect(view.get('[role="alert"] button').text()).toBe("metadata.reload");
    vi.mocked(metadata.get).mockResolvedValue({ ...item, revision: 12 } as never);
    await view.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(view.find('[role="alert"]').exists()).toBe(false);
});
it("requires association to place an unresolved episode instead of editing disconnected numbers", async () => {
    vi.mocked(metadata.get).mockResolvedValue({
        ...item,
        kind: "episode",
        season_number: null,
        episode_number: 103,
        can_associate_episode: true,
        metadata_library_id: 8,
    } as never);
    const view = await open(true);
    expect(view.find("#metadata-season_number").exists()).toBe(false);
    expect(view.find("#metadata-episode_number").exists()).toBe(false);
    expect(view.text()).toContain("metadata.associateEpisode");
});

it("unlocks a legacy globally locked field without unlocking other fields", async () => {
    vi.mocked(metadata.get).mockResolvedValue({ ...item, locked: true } as never);
    const view = await open();
    expect(view.find('input[type="checkbox"]').exists()).toBe(false);
    const titleRow = view.get("#metadata-title").element.parentElement?.parentElement;
    const lock = view.findAll("button").find((button) => button.element.parentElement === titleRow);
    if (!lock) throw new Error("Missing title lock");
    expect(lock.attributes("aria-pressed")).toBe("true");
    await lock.trigger("click");
    expect(lock.attributes("aria-pressed")).toBe("false");
    vi.mocked(metadata.update).mockImplementation(
        async (_, payload) => ({ ...item, locked: false, locked_fields: payload.locked_fields, revision: 8 }) as never,
    );
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(metadata.update).toHaveBeenCalledWith(
        1,
        expect.objectContaining({
            changes: {},
            locked: false,
            locked_fields: expect.arrayContaining(["overview", "poster", "backdrop"]),
        }),
    );
    expect(vi.mocked(metadata.update).mock.calls[0][1].locked_fields).not.toContain("title");
});

it.each([{ numberingLocks: [] }, { numberingLocks: ["season_number", "episode_number"] }])(
    "can clear all locks on an unidentified episode (existing numbering locks: $numberingLocks)",
    async ({ numberingLocks }) => {
        const episode = {
            ...item,
            kind: "episode",
            can_associate_episode: true,
            locked: true,
            locked_fields: numberingLocks,
        };
        vi.mocked(metadata.get).mockResolvedValue(episode as never);
        vi.mocked(metadata.update).mockResolvedValue({
            ...episode,
            locked: false,
            locked_fields: [],
            revision: 8,
        } as never);
        const view = await open();

        expect(view.find("#metadata-season_number").exists()).toBe(false);
        expect(view.find("#metadata-episode_number").exists()).toBe(false);

        for (const lock of view.findAll('button[aria-pressed="true"]')) await lock.trigger("click");
        await view.get("form").trigger("submit");
        await flushPromises();

        expect(metadata.update).toHaveBeenCalledWith(1, {
            expected_revision: 7,
            changes: {},
            locked: false,
            locked_fields: [],
        });
    },
);

it("ranks matching years and original titles without dropping alternatives", async () => {
    vi.mocked(metadata.get).mockResolvedValue({ ...item, provider_data: { discovery: { year: 2020 } } } as never);
    vi.mocked(metadata.search).mockResolvedValue([
        { title: "Original Sequel", year: 2020, provider: "tmdb", provider_id: "1" },
        { title: "Original", year: 2019, provider: "tmdb", provider_id: "2" },
        { title: "Local", original_title: "Original", year: 2020, provider: "tmdb", provider_id: "3" },
    ] as never);
    const view = await open(true);
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(view.findAll("li").map((row) => row.get(".font-medium").text())).toEqual([
        "Local 2020",
        "Original 2019",
        "Original Sequel 2020",
    ]);
});

it("shows identifiers as text and opens the correct association action", async () => {
    const view = await open();
    await view.get('[data-section="advanced"]').trigger("click");
    expect(view.get("dd").text()).toBe("10");
    expect(view.text()).not.toContain("metadata.order");
    expect(view.get("[data-associate]").text()).toBe("metadata.correctAssociation");
    await view.get("[data-associate]").trigger("click");
    expect(view.emitted("associate")).toHaveLength(1);
    await view.get("#metadata-title").setValue("Unsaved");
    expect(view.get("[data-associate]").attributes("disabled")).toBeDefined();
});
it("adds existing and new collections and locks the memberships on save", async () => {
    vi.mocked(metadata.collectionSuggestions).mockResolvedValue([{ id: 9, title: "Science fiction" }] as never);
    vi.mocked(metadata.update).mockResolvedValue(item as never);
    const view = await open();
    await view.get('[data-section="tags"]').trigger("click");
    const input = view.get("#metadata-collections");
    await input.trigger("focus");
    await input.setValue("Science");
    await vi.waitFor(() => expect(view.get('[role="option"]').text()).toBe("Science fiction"));
    await view.get('[role="option"]').trigger("click");
    await input.setValue("Weekend");
    await input.trigger("keydown", { key: "Enter" });
    await view.get("form").trigger("submit");
    expect(metadata.update).toHaveBeenCalledWith(
        1,
        expect.objectContaining({
            collections: [{ id: 9, title: "Science fiction" }, { title: "Weekend" }],
            locked_fields: ["overview", "collections"],
        }),
    );
});

it("matches collections through TMDB", async () => {
    vi.mocked(metadata.get).mockResolvedValue({ ...item, kind: "collection" } as never);
    vi.mocked(metadata.providers).mockResolvedValue({
        tmdb_configured: true,
        metadata_dir: "/metadata",
    });
    vi.mocked(metadata.search).mockResolvedValue([{ provider: "tmdb", provider_id: "2344", title: "Matrix" }] as never);
    vi.mocked(metadata.identify).mockResolvedValue({ id: 9, status: "pending" } as never);
    const view = await open(true);
    expect(view.find("select").exists()).toBe(false);
    await view.get("#metadata-query").setValue("Matrix");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(metadata.search).toHaveBeenCalledWith(
        "Matrix",
        "collection",
        "fr-FR",
        "tmdb",
        expect.any(AbortSignal),
        undefined,
    );
    const action = view.findAll("button").find((b) => b.text() === "metadata.identifyAction");
    if (!action) throw new Error("Missing collection match");
    await action.trigger("click");
    await flushPromises();
    expect(metadata.identify).toHaveBeenCalledWith(1, 7, "tmdb", "2344");
    expect(view.emitted("saved")).toHaveLength(1);
});

it("requires TMDB for collection search when TMDB is unavailable", async () => {
    vi.mocked(metadata.get).mockResolvedValue({ ...item, kind: "collection", provider_ids: {} } as never);
    vi.mocked(metadata.providers).mockResolvedValue({
        tmdb_configured: false,
        metadata_dir: "/metadata",
    });
    const view = await open(true);
    expect(view.text()).toContain("metadata.collectionProviderUnavailable");
    expect(view.get('button[type="submit"]').attributes("disabled")).toBeDefined();
});

it("previews the current match, searches from local hints and loads film details on demand", async () => {
    vi.mocked(metadata.get).mockResolvedValue({ ...item, search_title: "Matrix", search_year: 1999 } as never);
    const remote = { title: "Remote", provider: "tmdb", provider_id: "10", year: 2001, poster_url: "/old.jpg" };
    const movie = { title: "Matrix", provider: "tmdb", provider_id: "603", year: 1999, poster_url: "/matrix.jpg" };
    vi.mocked(metadata.preview)
        .mockResolvedValueOnce(remote as never)
        .mockResolvedValueOnce({ ...movie, directors: ["Lana", "Lilly"], runtime: 136 } as never);
    vi.mocked(metadata.search).mockResolvedValue([remote, movie] as never);
    const view = await open(true);
    expect(metadata.preview).toHaveBeenCalledWith("movie", "tmdb", "10", "fr-FR", expect.any(AbortSignal));
    expect(view.get("article").text()).toContain("Remote 2001");
    expect(view.get("article img").attributes("src")).toBe("/old.jpg");
    expect((view.get("#metadata-query").element as HTMLInputElement).value).toBe("Matrix");
    expect((view.get("#metadata-year").element as HTMLInputElement).value).toBe("1999");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(metadata.search).toHaveBeenCalledWith("Matrix", "movie", "fr-FR", "tmdb", expect.any(AbortSignal), 1999);
    expect(metadata.preview).toHaveBeenCalledTimes(1);
    expect(view.get("li img").attributes("src")).toBe("/matrix.jpg");
    expect(view.get("li").text()).toContain("Matrix 1999");
    expect(view.findAll("li")[1].text()).toContain("metadata.currentMatch");
    await view.get("li button").trigger("click");
    await flushPromises();
    expect(metadata.preview).toHaveBeenLastCalledWith("movie", "tmdb", "603", "fr-FR", expect.any(AbortSignal));
    expect(view.get("li").text()).toContain("Directed by");
    expect(view.text()).not.toContain("metadata.ignoreYear");
    expect(view.text()).not.toContain("metadata.detach");
    await view.get("#metadata-year").setValue("");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(metadata.search).toHaveBeenLastCalledWith(
        "Matrix",
        "movie",
        "fr-FR",
        "tmdb",
        expect.any(AbortSignal),
        undefined,
    );
});

it("ranks movies by proximity to the file duration without hiding unknown or longer cuts", async () => {
    vi.mocked(metadata.get).mockResolvedValue({ ...item, provider_ids: {} } as never);
    vi.mocked(metadata.search).mockResolvedValue(
        [null, 90, 126, 118].map((runtime, index) => ({
            title: "Original",
            provider: "tmdb",
            provider_id: String(index),
            runtime,
        })) as never,
    );
    const view = await open(true);
    await view.setProps({ durationSeconds: 120 * 60 });
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(view.text()).toContain("metadata.fileRuntime");
    expect(view.findAll("li").map((row) => row.get(".text-xs").text())).toEqual([
        "TMDB · 3",
        "TMDB · 2",
        "TMDB · 0",
        "TMDB · 1",
    ]);
    expect(view.get("li").text()).toContain("metadata.durationMinutes");
    await view.setProps({ durationSeconds: null });
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(view.get("li").text()).toContain("TMDB · 0");
});

it("offers server titles while typing and only saves the chosen title", async () => {
    vi.mocked(metadata.suggestions).mockResolvedValue(["Matrix", "Matrix Reloaded"]);
    const view = await open();
    const input = view.get("#metadata-title");
    await input.trigger("focus");
    await input.setValue("mat");
    await vi.waitFor(() => expect(view.findAll('[role="option"]')).toHaveLength(2));
    expect(metadata.suggestions).toHaveBeenCalledWith("title", "mat", expect.any(AbortSignal));
    await input.trigger("keydown", { key: "ArrowDown" });
    await input.trigger("keydown", { key: "Enter" });
    expect(view.find('[role="listbox"]').exists()).toBe(false);
    expect(metadata.update).not.toHaveBeenCalled();
    await view.get("form").trigger("submit");
    expect(metadata.update).toHaveBeenCalledWith(1, expect.objectContaining({ changes: { title: "Matrix" } }));
});

it("accepts accent-insensitive genre matches and rejects duplicate entries", async () => {
    vi.mocked(metadata.suggestions).mockResolvedValue(["Comédie", "COMÉDIE"]);
    const view = await open();
    await view.get('[data-section="tags"]').trigger("click");
    const input = view.get("#metadata-genres");
    await input.trigger("focus");
    await input.setValue("come");
    await vi.waitFor(() => expect(view.findAll('[role="option"]')).toHaveLength(1));
    await view.get('[role="option"]').trigger("click");
    await input.setValue("comedie");
    await input.trigger("keydown", { key: "Enter" });
    await view.get("form").trigger("submit");
    expect(metadata.update).toHaveBeenCalledWith(
        1,
        expect.objectContaining({
            changes: { genres: [{ name: "Drama" }, { name: "Comédie" }] },
        }),
    );
});

it("keeps a numeric title intact when the server clears a guessed year", async () => {
    vi.mocked(metadata.get).mockResolvedValue({
        ...item,
        kind: "series",
        provider_ids: {},
        provider_data: { discovery: { title: "Paris Police", year: 1900 } },
        search_title: "Paris Police 1900",
        search_year: null,
    } as never);
    vi.mocked(metadata.search).mockResolvedValue([]);
    const view = await open(true);
    expect((view.get("#metadata-year").element as HTMLInputElement).value).toBe("");
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(metadata.search).toHaveBeenCalledTimes(1);
    expect(metadata.search).toHaveBeenCalledWith(
        "Paris Police 1900",
        "series",
        "fr-FR",
        "tmdb",
        expect.any(AbortSignal),
        undefined,
    );
});

it("retries an empty manual search once without its year and discloses the fallback", async () => {
    vi.mocked(metadata.get).mockResolvedValue({ ...item, search_title: "Matrix", search_year: 1998 } as never);
    vi.mocked(metadata.search)
        .mockResolvedValueOnce([])
        .mockResolvedValueOnce([{ title: "Matrix", year: 1999, provider: "tmdb", provider_id: "603" }] as never);
    const view = await open(true);
    await view.get("form").trigger("submit");
    await flushPromises();
    expect(vi.mocked(metadata.search).mock.calls.map((call) => call[5])).toEqual([1998, undefined]);
    expect(view.text()).toContain("metadata.widenedSearch");
    expect(view.get("li").text()).toContain("Matrix 1999");
    await view.get("#metadata-query").setValue("Other");
    expect(view.text()).not.toContain("metadata.widenedSearch");
});

it("shows numbering conflicts and submits the season source with the current revision", async () => {
    vi.mocked(metadata.get).mockResolvedValue({
        ...item,
        kind: "series",
        provider_ids: {},
        provider_data: { match_issue: "numbering" },
    } as never);
    const view = await open(true);
    expect(view.text()).toContain("matching.numbering");
    const form = view.get("details form");
    await form.get("button").trigger("click");
    const inputs = form.findAll("input");
    await inputs[0].setValue("2");
    await inputs[1].setValue("42174");
    await form.trigger("submit");
    await flushPromises();
    expect(metadata.mapSeasons).toHaveBeenCalledWith(1, 7, [{ local: 2, tmdb: "42174", season: 1 }]);
});
