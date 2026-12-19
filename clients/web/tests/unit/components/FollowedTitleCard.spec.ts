import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { reader, watchlist } from "@/api/client";
import FollowedTitleCard from "@/components/FollowedTitleCard.vue";

vi.mock("vue-router", async (original) => ({
    ...(await original<typeof import("vue-router")>()),
    useRoute: () => ({ fullPath: "/watchlist" }),
}));

it("removes an unavailable title only from its poster menu and restores focus on Escape", async () => {
    const follow = vi.spyOn(watchlist, "follow").mockResolvedValue(false);
    const view = mount(FollowedTitleCard, {
        attachTo: document.body,
        props: {
            title: {
                title: "Secret Level",
                kind: "series",
                tmdb_id: 261579,
                poster: null,
                year: 2024,
                item_id: null,
                new_arrival: false,
            },
        },
        global: { stubs: { RouterLink: { template: "<a><slot /></a>" }, Teleport: true } },
    });
    try {
        const trigger = view.get(".watch-state-trigger");
        expect(view.findAll("button")).toHaveLength(1);
        expect(trigger.element.closest("a")).toBeNull();
        await trigger.trigger("click");
        await flushPromises();
        const remove = view.get('[aria-label="watchlist.remove"]');
        expect(remove.text()).toBe("watchlist.remove");
        expect(document.activeElement).toBe(remove.element);
        await remove.trigger("keydown", { key: "Escape" });
        expect(document.activeElement).toBe(trigger.element);
        expect(follow).not.toHaveBeenCalled();
        await trigger.trigger("click");
        await view.get('[aria-label="watchlist.remove"]').trigger("click");
        await flushPromises();
        expect(follow).toHaveBeenCalledExactlyOnceWith({ kind: "series", tmdb_id: 261579 }, "en", false);
        expect(view.emitted("changed")).toHaveLength(1);
        expect(trigger.attributes("aria-expanded")).toBe("false");
    } finally {
        view.unmount();
        follow.mockRestore();
    }
});

it("keeps only the series status on the poster", async () => {
    const load = vi.spyOn(reader, "seriesStatuses").mockResolvedValue({ "261579": "returning" });
    vi.stubGlobal(
        "IntersectionObserver",
        class {
            constructor(private callback: (entries: { target: Element; isIntersecting: boolean }[]) => void) {}
            observe(target: Element) {
                queueMicrotask(() => this.callback([{ target, isIntersecting: true }]));
            }
            unobserve() {}
            disconnect() {}
        },
    );
    const view = mount(FollowedTitleCard, {
        props: {
            title: {
                title: "Secret Level",
                kind: "series",
                tmdb_id: 261579,
                poster: null,
                year: 2024,
                item_id: null,
                new_arrival: false,
            },
        },
        global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    try {
        await flushPromises();
        expect(load).toHaveBeenCalledExactlyOnceWith([261579], expect.any(AbortSignal));
        expect(view.find("a .bottom-0").exists()).toBe(false);
        expect(view.get("a .poster-banner").text()).toBe("items.seriesStatus.returning");
        expect(
            view
                .get("a .poster-banner")
                .classes()
                .some((name) => name.endsWith("opacity-0")),
        ).toBe(false);
    } finally {
        view.unmount();
        vi.unstubAllGlobals();
        load.mockRestore();
    }
});
