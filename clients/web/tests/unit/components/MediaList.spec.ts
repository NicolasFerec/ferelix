import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { nextTick, ref } from "vue";
import { items, metadata } from "@/api/client";
import MediaList from "@/components/MediaList.vue";

const admin = ref(true);
vi.mock("@/api/client", () => ({
    items: { watchSelection: vi.fn() },
    metadata: { refreshSelection: vi.fn() },
}));
vi.mock("@/composables/useUser", () => ({ useUser: () => ({ isAdmin: admin }) }));
vi.mock("vue-router", () => ({ useRoute: () => ({ fullPath: "/library/1" }) }));

let view: VueWrapper;
beforeEach(() => {
    admin.value = true;
    vi.resetAllMocks();
    view = mount(MediaList, {
        props: {
            items: [
                ...[1, 2, 3, 4, 5].map((id) => ({ id, kind: "movie", title: String(id), watched: false })),
                { id: 8, item_id: 6, file_name: "a.mkv", watched: true },
                { id: 9, file_name: "b.mkv" },
            ] as never,
        },
        global: {
            stubs: {
                ItemCard: true,
                MediaCard: true,
                Teleport: true,
                ModalDialog: { template: '<div role="dialog"><slot/><slot name="footer"/></div>' },
            },
        },
    });
});
afterEach(() => view.unmount());

const buttons = () => view.findAll("button[aria-pressed]");
const checked = () => buttons().flatMap((b, i) => (b.attributes("aria-pressed") === "true" ? [i + 1] : []));
const action = (name: string) => {
    const button = view.findAll("button").find((b) => b.text() === name);
    if (!button) throw new Error("Missing action " + name);
    return button;
};

it("fades the selection control with the poster and ignores caption hover", () => {
    const classes = view.get(".poster-select").classes();
    expect(classes).toContain("motion-safe:transition-opacity");
    expect(classes).toContain("group-has-[.poster-surface:hover]/select:opacity-100");
    expect(classes).toContain("hover:opacity-100");
    expect(classes).not.toContain("group-hover/select:opacity-100");
});

it("toggles, replaces a range, extends it, and clears with Escape", async () => {
    expect(buttons()).toHaveLength(6);
    expect(view.findAll(".poster-select")).toHaveLength(6);
    await buttons()[0].trigger("click");
    expect(view.find(".poster-select").exists()).toBe(false);
    await buttons()[2].trigger("click", { ctrlKey: true });
    await buttons()[4].trigger("click", { shiftKey: true });
    expect(checked()).toEqual([3, 4, 5]);
    await buttons()[1].trigger("click", { metaKey: true, shiftKey: true });
    expect(checked()).toEqual([2, 3, 4, 5]);
    await buttons()[3].trigger("click");
    expect(checked()).toEqual([2, 3, 5]);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "a", ctrlKey: true }));
    await nextTick();
    expect(checked()).toEqual([1, 2, 3, 4, 5, 6]);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await nextTick();
    expect(checked()).toEqual([]);
    expect(view.find('section[aria-label="selection.actions"]').exists()).toBe(false);
});

it("shows only applicable actions as the committed selection changes", async () => {
    const expectActions = (mark: boolean, unmark: boolean) => {
        expect(view.text().includes("items.markWatched")).toBe(mark);
        expect(view.text().includes("items.markUnwatched")).toBe(unmark);
    };
    await buttons()[0].trigger("click");
    expectActions(true, false);
    await buttons()[5].trigger("mouseenter", { shiftKey: true });
    expectActions(true, false);
    await buttons()[5].trigger("click");
    expectActions(true, true);
    await buttons()[0].trigger("click");
    expectActions(false, true);
    await view.setProps({ items: [{ id: 8, item_id: 6, file_name: "a.mkv", watched: false }] });
    expectActions(true, false);
});

it("uses the watched badge state for partial episodes and series", async () => {
    await view.setProps({
        items: [
            { id: 1, kind: "episode", watched: false, resume_active: true },
            { id: 2, kind: "series", watched: false, watched_episode_count: 2 },
        ],
    });
    await buttons()[0].trigger("click");
    await buttons()[1].trigger("click");
    expect(view.text()).toContain("items.markWatched");
    expect(view.text()).not.toContain("items.markUnwatched");
});

it.each([true, false])("previews and confirms watch status %s on editorial IDs", async (watched) => {
    admin.value = false;
    await buttons()[0].trigger("click");
    await buttons()[5].trigger("click");
    expect(view.text()).not.toContain("metadata.refresh");
    vi.mocked(items.watchSelection)
        .mockResolvedValueOnce({ count: 2, revision_token: "snapshot", applied: false })
        .mockResolvedValueOnce({ count: 2, revision_token: "snapshot", applied: true });
    await action(watched ? "items.markWatched" : "items.markUnwatched").trigger("click");
    await flushPromises();
    expect(items.watchSelection).toHaveBeenCalledWith([1, 6], watched, undefined);
    expect(view.emitted("changed")).toBeUndefined();
    await action("items.confirm").trigger("click");
    await flushPromises();
    expect(items.watchSelection).toHaveBeenLastCalledWith([1, 6], watched, "snapshot");
    expect(view.emitted("changed")).toHaveLength(1);
    expect(checked()).toEqual([]);
});

it("keeps skipped titles selected after a grouped metadata refresh", async () => {
    vi.mocked(metadata.refreshSelection).mockResolvedValue({ skipped: [2] });
    await buttons()[0].trigger("click");
    await action("selection.all").trigger("click");
    await action("metadata.refresh").trigger("click");
    await flushPromises();
    expect(metadata.refreshSelection).toHaveBeenCalledWith([1, 2, 3, 4, 5, 6]);
    expect(checked()).toEqual([2]);
    expect(view.get('[role="alert"]').text()).toBe("selection.skipped");
});

it("previews ranges and toggles without modifying the committed selection until click", async () => {
    await buttons()[0].trigger("click");
    await buttons()[2].trigger("click");
    const highlighted = () => buttons().flatMap((b, i) => (b.find("svg").exists() ? [i + 1] : []));
    const key = async (type: string, value: string, shiftKey = false, ctrlKey = false) => {
        document.dispatchEvent(new KeyboardEvent(type, { key: value, shiftKey, ctrlKey }));
        await nextTick();
    };
    await buttons()[4].trigger("mouseenter");
    await key("keydown", "Shift", true);
    expect(highlighted()).toEqual([3, 4, 5]);
    expect(checked()).toEqual([1, 3]);
    await key("keydown", "Control", true, true);
    expect(highlighted()).toEqual([1, 3, 4, 5]);
    await key("keyup", "Shift", false, true);
    expect(highlighted()).toEqual([1, 3, 5]);
    await buttons()[0].trigger("mouseenter", { ctrlKey: true });
    expect(highlighted()).toEqual([3]);
    await key("keyup", "Control");
    expect(highlighted()).toEqual([1, 3]);
    await buttons()[4].trigger("mouseenter", { shiftKey: true });
    await buttons()[4].trigger("mouseleave");
    expect(highlighted()).toEqual([1, 3]);
    await buttons()[4].trigger("click", { shiftKey: true });
    expect(checked()).toEqual([3, 4, 5]);
});
