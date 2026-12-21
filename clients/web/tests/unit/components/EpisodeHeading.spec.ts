import { mount, RouterLinkStub } from "@vue/test-utils";
import { expect, it } from "vitest";
import ItemHeading from "@/components/ItemHeading.vue";

it.each([
    [42, "42"],
    [7, "direct"],
] as const)("links to the correct season for episode parent %i", (parent, season) => {
    const view = mount(ItemHeading, {
        props: {
            item: {
                title: "Pilot",
                genres: [],
                kind: "episode",
                series_preview: { title: "Happy!" },
                series_id: 7,
                parent_id: parent,
                season_number: parent === 7 ? null : 5,
                episode_number: 12,
            } as never,
        },
        global: { stubs: { RouterLink: RouterLinkStub } },
    });
    expect(view.get("h1 a").text()).toBe("Happy!");
    expect(view.get("h2").text()).toBe("Pilot");
    expect(view.get("header").text()).toMatch(/Happy!.*items.episodeLabel.*Pilot/);
    expect(view.text().includes("items.seasonNumber")).toBe(parent !== 7);
    expect(view.getComponent(RouterLinkStub).props("to")).toEqual({ path: "/items/7", query: { season } });
    view.unmount();
});

it("keeps the episode heading separate when the series preview is missing", async () => {
    const item = { kind: "episode", title: "Pilot", genres: [] };
    const view = mount(ItemHeading, {
        props: { item: { ...item, series_id: 7 } as never },
        global: { stubs: { RouterLink: RouterLinkStub } },
    });
    expect(view.get("a").text()).toBe("items.viewSeries");
    expect(view.get("h1").text()).toBe("Pilot");
    await view.setProps({ item: { ...item, series_preview: { title: "Happy!" } } as never });
    expect(view.find("a").exists()).toBe(false);
    expect(view.get("h1").text()).toBe("Happy!");
    expect(view.get("h2").text()).toBe("Pilot");
    view.unmount();
});
