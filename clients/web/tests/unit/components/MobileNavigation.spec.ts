import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import MobileNavigation from "@/components/MobileNavigation.vue";

it("keeps the library tab active inside a library and the arrivals badge on the watchlist", async () => {
    const router = createRouter({
        history: createMemoryHistory(),
        routes: ["home", "libraries", "watchlist", "search", "library"].map((name) => ({
            name,
            path: name === "home" ? "/" : name === "library" ? "/library/:id" : `/${name}`,
            component: { template: "<div />" },
        })),
    });
    await router.push("/");
    const view = mount(MobileNavigation, { props: { arrivals: 2 }, global: { plugins: [router] } });
    expect(view.findAll("a").map((link) => link.attributes("href"))).toEqual([
        "/",
        "/libraries",
        "/watchlist",
        "/search",
    ]);
    expect(view.get('a[href="/watchlist"] [role="status"]').text()).toBe("2");
    for (const path of ["/", "/libraries", "/library/42", "/watchlist", "/search?q=Orbite"]) {
        await router.push(path);
        const active = view.findAll("a[aria-current]");
        expect(active).toHaveLength(1);
        expect(active[0]?.attributes("href")).toBe(path === "/library/42" ? "/libraries" : path.split("?")[0]);
    }
    await view.setProps({ arrivals: 0 });
    expect(view.find('[role="status"]').exists()).toBe(false);
    view.unmount();
});
