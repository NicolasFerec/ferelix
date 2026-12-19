import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import { createRouter, createWebHistory } from "vue-router";
import BackLink from "@/components/BackLink.vue";

async function setup() {
    window.history.replaceState(null, "", "/");
    const history = createWebHistory();
    const router = createRouter({
        history,
        routes: [{ path: "/:pathMatch(.*)*", component: BackLink }],
    });
    const view = mount(BackLink, { global: { plugins: [router] } });
    await router.isReady();
    async function back(expected: string) {
        expect(view.get("a").attributes("href")).toBe(expected);
        const done = new Promise<void>((resolve) => {
            const stop = router.afterEach(() => {
                stop();
                resolve();
            });
        });
        await view.get("a").trigger("click");
        await done;
        expect(router.currentRoute.value.fullPath).toBe(expected);
    }
    return {
        router,
        view,
        back,
        close: () => {
            view.unmount();
            history.destroy();
        },
    };
}

it.each(["/items/2", "/discovery/movie/9"])("unwinds a person and %s without adding history entries", async (path) => {
    const { router, view, back, close } = await setup();
    try {
        const library = "/library/1?tab=library&page=3";
        await router.push(library);
        await router.push({ path: "/items/1", query: { returnTo: library } });
        const first = router.currentRoute.value.fullPath;
        await router.push("/people/13");
        await router.push({ path, query: { returnTo: "/people/13" } });
        expect(view.get("a svg").attributes("aria-hidden")).toBe("true");
        const length = window.history.length;
        await back("/people/13");
        await back(first);
        await back(library);
        expect(window.history.length).toBe(length);
    } finally {
        close();
    }
});

it("replaces a direct link when the requested page is not the previous entry", async () => {
    const { router, back, close } = await setup();
    try {
        await router.push({ path: "/items/1", query: { returnTo: "/search?q=Matrix" } });
        const length = window.history.length;
        await back("/search?q=Matrix");
        expect(window.history.length).toBe(length);
    } finally {
        close();
    }
});

it.each(["//elsewhere.test", "/people/13?foo=1", "/play/7"])("avoids returning to %s", async (returnTo) => {
    const { router, back, close } = await setup();
    try {
        await router.push({ path: "/people/13", query: { returnTo } });
        await back("/");
    } finally {
        close();
    }
});
