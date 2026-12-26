import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { type HomepageRow, type Library, libraries } from "@/api/client";
import LibrariesView from "@/views/LibrariesView.vue";

vi.mock("@/components/MenuBar.vue", () => ({ default: { template: "<header />" } }));
vi.mock("@/api/client", () => ({
    libraries: { getLibraries: vi.fn(), getHomepageRows: vi.fn() },
    items: { artworkUrl: (path?: string) => path },
}));

async function openDirectory() {
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [
            { name: "libraries", path: "/libraries", component: LibrariesView },
            { name: "library", path: "/library/:id", component: { template: "<main/>" } },
        ],
    });
    await router.push("/libraries");
    const view = mount(LibrariesView, { global: { plugins: [router] } });
    await flushPromises();
    return view;
}

const films = { id: 1, name: "Cinema", library_type: "movie" } as Library;

it("shows only accessible libraries with at most two distinct posters from their own rows", async () => {
    vi.mocked(libraries.getLibraries).mockResolvedValueOnce([films]);
    const row = (id: number, ...paths: string[]) =>
        ({ library_id: id, items: paths.map((poster_url) => ({ poster_url })) }) as HomepageRow;
    vi.mocked(libraries.getHomepageRows).mockResolvedValueOnce([
        row(2, "/other"),
        row(1, "/one", "/one"),
        row(1, "/two", "/three"),
    ]);
    const view = await openDirectory();
    expect(view.findAll("main a")).toHaveLength(1);
    expect(view.get("main a").attributes("href")).toBe("/library/1");
    expect(view.findAll("img").map((image) => image.attributes("src"))).toEqual(["/one", "/two"]);
    view.unmount();
});

it("allows retry and navigation even if recommendations are unavailable", async () => {
    vi.mocked(libraries.getLibraries).mockRejectedValueOnce(new Error()).mockResolvedValueOnce([films]);
    vi.mocked(libraries.getHomepageRows).mockRejectedValueOnce(new Error());
    const view = await openDirectory();
    await view.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(view.get("main a").text()).toContain("Cinema");
    view.unmount();
});
