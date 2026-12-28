import { mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { nextTick } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";
import type { Library } from "@/api/client";
import AdminIcon from "@/components/AdminIcon.vue";
import MenuBar from "@/components/MenuBar.vue";

vi.mock("@/composables/useUser", () => ({
    useUser: () => ({ loadUser: vi.fn(), user: { value: null }, isAdmin: false }),
}));
vi.mock("@/composables/useWatchlistArrivals", () => ({ useWatchlistArrivals: () => 3 }));
vi.mock("@/services/accounts", () => ({ viewer: () => false }));

afterEach(() => vi.unstubAllGlobals());

it("keeps the active library, custom icons and arrival badge when switching layouts", async () => {
    const media = Object.assign(new EventTarget(), { matches: true });
    const match = vi.fn(() => media);
    vi.stubGlobal("matchMedia", match);
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [
            "home",
            "watchlist",
            "library",
            "libraries",
            "search",
            "profile",
            "accounts",
            "devices",
            "tv",
            "settings",
        ].map((name) => ({
            name,
            path: name === "home" ? "/" : name === "library" ? "/library/:id" : `/${name}`,
            component: { template: "<main/>" },
        })),
    });
    await router.push("/library/2");
    const view = mount(MenuBar, {
        props: {
            menuLibraries: [
                { id: 1, name: "Cinema", library_type: "movie" },
                { id: 2, name: "Anime", library_type: "tv_show", icon: "star" },
                { id: 3, name: "Series", library_type: "tv_show" },
            ] as Library[],
        },
        global: { plugins: [router], stubs: { InlineSearch: true, Notices: true } },
    });
    expect(match).toHaveBeenCalledWith("(min-width: 48rem) and (hover: hover) and (pointer: fine)");
    const nav = view.get(".desktop-menu nav");
    expect(nav.get('[aria-current="page"]').text()).toBe("Anime");
    expect(nav.findAllComponents(AdminIcon).map((icon) => icon.props("name"))).toEqual([
        "home",
        "bookmark",
        "movie",
        "star",
        "tv_show",
    ]);
    expect(nav.get('[role="status"]').text()).toBe("3");
    expect(view.find("#mobile-navigation").exists()).toBe(false);
    media.matches = false;
    media.dispatchEvent(new Event("change"));
    await nextTick();
    expect(view.find(".desktop-menu").exists()).toBe(false);
    expect(view.get("#mobile-navigation").findAll("a")).toHaveLength(4);
    expect(view.get('#mobile-navigation [aria-current="location"]').attributes("href")).toBe("/libraries");
    expect(view.findAll("inline-search-stub")).toHaveLength(1);
    view.unmount();
});
