import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ref } from "vue";
import { type ItemDetail, items, metadata, watchlist } from "@/api/client";
import WatchStateMenu from "@/components/WatchStateMenu.vue";

const admin = ref(false);
vi.mock("@/composables/useUser", () => ({ useUser: () => ({ isAdmin: admin }) }));
vi.mock("@/api/client", () => ({
    metadata: { get: vi.fn(), refresh: vi.fn(), detach: vi.fn() },
    watchlist: { add: vi.fn(), remove: vi.fn(), follow: vi.fn() },
    items: { setWatched: vi.fn(), bulkWatched: vi.fn(), get: vi.fn() },
}));
let wrapper: VueWrapper | undefined;
const movie = {
    id: 7,
    kind: "movie",
    title: "Matrix",
    provider_ids: { tmdb: "603" },
    playable_file_id: 16,
    in_watchlist: false,
    metadata_locale: "fr-FR",
} as ItemDetail;
beforeEach(() => {
    admin.value = false;
    vi.resetAllMocks();
    vi.mocked(items.get).mockResolvedValue(movie);
    vi.mocked(metadata.get).mockResolvedValue({ id: 7, revision: 42, provider_ids: movie.provider_ids } as never);
});
afterEach(() => wrapper?.unmount());
function open(kind: "episode" | "series" | "movie" = "episode") {
    const view = mount(WatchStateMenu, {
        props: { itemId: 7, kind, watched: false, stateRevision: 3 },
        global: {
            stubs: {
                Teleport: { props: ["to"], template: "<slot />" },
                MetadataEditor: true,
                ModalDialog: { template: '<div role="dialog"><slot /><slot name="footer" /></div>' },
            },
        },
    });
    wrapper = view;
    return view;
}
it("can clear an unfinished movie without first marking it watched", async () => {
    const view = open("movie");
    await view.get(".watch-state-trigger").trigger("click");
    expect(view.findAll(".watch-state-action")).toHaveLength(1);
    await view.setProps({ resumeActive: true });
    const actions = view.findAll(".watch-state-action");
    expect(actions.map((action) => action.text())).toEqual(["items.markWatched", "items.markUnwatched"]);
    vi.mocked(items.setWatched).mockResolvedValue({ watched: false, state_revision: 4 } as never);
    await actions[1]!.trigger("click");
    await flushPromises();
    expect(items.setWatched).toHaveBeenCalledExactlyOnceWith(7, false, 3);
    expect(view.emitted("changed")).toHaveLength(1);
    await view.setProps({ watched: true });
    await view.get(".watch-state-trigger").trigger("click");
    expect(view.findAll(".watch-state-action").map((action) => action.text())).toEqual(["items.markUnwatched"]);
});
it("only displays the confirmed watched state after a successful revision update", async () => {
    let finish: (value: never) => void = () => {};
    vi.mocked(items.setWatched).mockReturnValue(
        new Promise((resolve) => {
            finish = resolve;
        }),
    );
    const view = open();
    await view.get(".watch-state-trigger").trigger("click");
    await view.get(".watch-state-action").trigger("click");
    expect(items.setWatched).toHaveBeenCalledWith(7, true, 3);
    expect(view.get(".watch-state-trigger").attributes("title")).toBe("items.markWatched");
    finish({ watched: true, state_revision: 4 } as never);
    await flushPromises();
    expect(view.get(".watch-state-trigger").attributes("title")).toBe("items.markUnwatched");
    expect(view.emitted("changed")).toHaveLength(1);
});
it("loads a conflicting current revision before the user retries", async () => {
    vi.mocked(items.setWatched).mockRejectedValueOnce(Object.assign(new Error("changed"), { status: 409 }));
    vi.mocked(items.get).mockResolvedValue({ watched: true, state_revision: 5 } as never);
    const view = open();
    await view.get(".watch-state-trigger").trigger("click");
    await view.get(".watch-state-action").trigger("click");
    await flushPromises();
    expect(view.get('[role="alert"]').text()).toContain("items.stateConflict");
    expect(view.emitted("changed")).toBeUndefined();
    vi.mocked(items.setWatched).mockResolvedValue({ watched: false, state_revision: 6 } as never);
    await view.get(".watch-state-trigger").trigger("click");
    await view.get(".watch-state-action").trigger("click");
    await flushPromises();
    expect(items.setWatched).toHaveBeenLastCalledWith(7, false, 5);
});
it("previews a container and requires the exact snapshot token to confirm", async () => {
    vi.mocked(items.bulkWatched)
        .mockResolvedValueOnce({ count: 24, revision_token: "snapshot-A", applied: false } as never)
        .mockResolvedValueOnce({ count: 24, revision_token: "snapshot-A", applied: true } as never);
    const view = open("series");
    await view.get(".watch-state-trigger").trigger("click");
    await view.get(".watch-state-action").trigger("click");
    await flushPromises();
    expect(items.bulkWatched).toHaveBeenCalledOnce();
    expect(items.bulkWatched).toHaveBeenCalledWith(7, true);
    await view.get('[role="dialog"] .button-primary').trigger("click");
    await flushPromises();
    expect(items.bulkWatched).toHaveBeenLastCalledWith(7, true, "snapshot-A");
    expect(view.find('[role="dialog"]').exists()).toBe(false);
});
it("discards a stale bulk preview and never reports unconfirmed changes", async () => {
    vi.mocked(items.bulkWatched)
        .mockResolvedValueOnce({ count: 24, revision_token: "old" } as never)
        .mockRejectedValueOnce(Object.assign(new Error("changed"), { status: 409 }));
    const view = open("series");
    await view.get(".watch-state-trigger").trigger("click");
    await view.get(".watch-state-action").trigger("click");
    await flushPromises();
    await view.get('[role="dialog"] .button-primary').trigger("click");
    await flushPromises();
    expect(view.get('[role="alert"]').text()).toContain("items.stateConflict");
    expect(view.find('[role="dialog"] .button-primary').exists()).toBe(false);
    expect(view.emitted("changed")).toBeUndefined();
});
it("marks an item directly from its detail action and offers the reverse action", async () => {
    vi.mocked(items.setWatched).mockResolvedValue({ watched: true, state_revision: 4 } as never);
    const view = open();
    await view.setProps({ direct: true });
    expect(view.find(".watch-state-trigger").exists()).toBe(false);
    expect(view.get("button").attributes("aria-label")).toBe("items.markWatched");
    await view.get("button").trigger("click");
    await flushPromises();
    expect(items.setWatched).toHaveBeenCalledExactlyOnceWith(7, true, 3);
    expect(view.get("button").attributes("aria-label")).toBe("items.markUnwatched");
});

it("opens the selected episode editor for an admin and refreshes the list on save", async () => {
    admin.value = true;
    const view = open();
    await view.get(".watch-state-trigger").trigger("click");
    await view.get('[id] > button[aria-haspopup="dialog"]').trigger("click");
    expect(view.find(".watch-state-action").exists()).toBe(false);
    const editor = view.getComponent({ name: "MetadataEditor" });
    expect(editor.props("itemId")).toBe(7);
    editor.vm.$emit("saved");
    await flushPromises();
    expect(view.emitted("changed")).toHaveLength(1);
    expect(view.findComponent({ name: "MetadataEditor" }).exists()).toBe(false);
    expect(items.setWatched).not.toHaveBeenCalled();
});

it.each(["series", "episode"] as const)("hides episode editing outside an admin episode menu (%s)", async (kind) => {
    admin.value = kind === "series";
    const view = open(kind);
    await view.get(".watch-state-trigger").trigger("click");
    expect(view.text()).not.toContain("metadata.edit");
});

it("reveals horizontal poster actions on hover, keyboard focus and touch", () => {
    const trigger = open().get(".watch-state-trigger");
    expect(trigger.classes()).toEqual(
        expect.arrayContaining([
            "bg-transparent",
            "opacity-0",
            "group-hover/poster:opacity-100",
            "focus-visible:opacity-100",
            "aria-expanded:opacity-100",
            "[@media(hover:none)]:opacity-100",
            "text-gray-300",
            "hover:text-white",
            "focus-visible:text-white",
            "aria-expanded:text-white",
        ]),
    );
    expect(trigger.findAll("circle").map((dot) => dot.attributes("cy"))).toEqual(["12", "12", "12"]);
});

it.each(["movie", "series", "episode"] as const)("opens the %s editor directly from its poster", async (kind) => {
    admin.value = true;
    const view = open(kind);
    const pencil = view.get(".poster-edit");
    expect(pencil.classes()).toEqual(expect.arrayContaining(["left-0", "bottom-0", "group-hover/poster:opacity-100"]));
    const actionStyles = (classes: string[]) => classes.filter((name) => name.includes("text-")).sort();
    expect(actionStyles(pencil.classes())).toEqual(actionStyles(view.get(".watch-state-trigger").classes()));
    await pencil.trigger("click");
    expect(view.getComponent({ name: "MetadataEditor" }).props("itemId")).toBe(7);
    expect(view.find(".watch-state-action").exists()).toBe(false);
    expect(view.emitted("changed")).toBeUndefined();
});

it("reserves the poster pencil for admins", async () => {
    const view = open("movie");
    expect(view.find(".poster-edit").exists()).toBe(false);
    admin.value = true;
    await flushPromises();
    expect(view.find(".poster-edit").exists()).toBe(true);
    expect(view.find(".watch-state-trigger").exists()).toBe(true);
    await view.setProps({ direct: true });
    expect(view.find(".poster-edit").exists()).toBe(false);
});

async function openActions(kind: "movie" | "series" = "movie") {
    const view = open(kind);
    expect(items.get).not.toHaveBeenCalled();
    await view.get(".watch-state-trigger").trigger("click");
    await flushPromises();
    expect(items.get).toHaveBeenCalledOnce();
    return view;
}

it("only loads association actions on demand and opens the correction editor", async () => {
    admin.value = true;
    const view = await openActions();
    expect(view.text()).toContain("metadata.detach");
    expect(metadata.get).not.toHaveBeenCalled();
    await view
        .findAll("button")
        .find((b) => b.text() === "metadata.correctAssociation")!
        .trigger("click");
    expect(view.getComponent({ name: "MetadataEditor" }).props("association")).toBe(true);
    expect(view.find(".watch-state-action").exists()).toBe(false);
});

it("cancels the request on close and checks the association again on reopen", async () => {
    admin.value = true;
    let resolve!: (value: ItemDetail) => void;
    vi.mocked(items.get).mockReturnValueOnce(
        new Promise((done) => {
            resolve = done;
        }),
    );
    const view = await openActions();
    expect(view.find(".watch-state-action").exists()).toBe(true);
    await view.get(".watch-state-trigger").trigger("click");
    expect(vi.mocked(items.get).mock.calls[0][1]?.aborted).toBe(true);
    vi.mocked(items.get).mockResolvedValueOnce({ ...movie, provider_ids: {}, association_detached: true });
    await view.get(".watch-state-trigger").trigger("click");
    resolve(movie);
    await flushPromises();
    expect(view.text()).toContain("metadata.associate");
    expect(view.text()).not.toMatch(/metadata\.(correctAssociation|detach|refresh)/);
});

it("requires confirmation and the current revision before detaching from the poster", async () => {
    admin.value = true;
    const view = await openActions();
    await view
        .findAll("button")
        .find((b) => b.text() === "metadata.detach")!
        .trigger("click");
    await flushPromises();
    expect(metadata.detach).not.toHaveBeenCalled();
    await view.get('[role="dialog"] .button-primary').trigger("click");
    await flushPromises();
    expect(metadata.detach).toHaveBeenCalledExactlyOnceWith(7, 42);
    expect(view.emitted("changed")).toHaveLength(1);
});

it("refreshes the entire series from the poster", async () => {
    admin.value = true;
    vi.mocked(items.get).mockResolvedValue({ ...movie, kind: "series", playable_file_id: null });
    const view = await openActions("series");
    await view
        .findAll("button")
        .find((b) => b.text() === "metadata.refresh")!
        .trigger("click");
    await flushPromises();
    expect(metadata.refresh).toHaveBeenCalledExactlyOnceWith(7, 42, "unlocked");
});

it("offers readers watchlist actions without metadata controls and uses the file ID", async () => {
    vi.mocked(watchlist.add).mockResolvedValue({ in_watchlist: true } as never);
    const view = await openActions();
    expect(view.text()).not.toContain("metadata.");
    await view.get('[aria-label="watchlist.add"]').trigger("click");
    await flushPromises();
    expect(watchlist.add).toHaveBeenCalledExactlyOnceWith(16);
    expect(view.emitted("changed")).toHaveLength(1);
    vi.mocked(items.get).mockResolvedValue({ ...movie, in_watchlist: true });
    await view.get(".watch-state-trigger").trigger("click");
    await flushPromises();
    await view.get('[aria-label="watchlist.remove"]').trigger("click");
    expect(watchlist.remove).toHaveBeenCalledExactlyOnceWith(16);
});

it.each([true, false])("uses a series TMDB target with existing follow state %s", async (followed) => {
    vi.mocked(items.get).mockResolvedValue({
        ...movie,
        kind: "series",
        playable_file_id: null,
        followed_tmdb_id: followed ? 603 : null,
        in_watchlist: followed,
    });
    const view = await openActions("series");
    await view.get("[aria-pressed]").trigger("click");
    expect(watchlist.follow).toHaveBeenCalledExactlyOnceWith({ kind: "series", tmdb_id: 603 }, "fr-FR", !followed);
});
