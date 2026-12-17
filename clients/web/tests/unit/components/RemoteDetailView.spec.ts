import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { reader } from "@/api/client";
import RemoteDetailView from "@/views/RemoteDetailView.vue";

vi.mock("vue-router", async (importOriginal) => ({
    ...(await importOriginal<typeof import("vue-router")>()),
    useRouter: () => ({ options: { history: { state: { back: null } } } }),
    useRoute: () => ({ params: { kind: "movie", id: "42" }, query: { returnTo: "/people/13" } }),
}));

it("opens the remote title without offering playback or local actions", async () => {
    const load = vi.spyOn(reader, "remoteDetail").mockResolvedValue({
        title: "Test",
        kind: "movie",
        overview: "Synopsis",
        year: 2005,
        duration_seconds: 7200,
        tagline: null,
        metadata_locale: "fr-FR",
        age_rating: null,
        genres: [],
        credits: [],
        trailer: null,
        poster_url: null,
        backdrop_url: null,
        tmdb_score: 8,
        tmdb_vote_count: 21,
    });
    const view = mount(RemoteDetailView, {
        global: { stubs: { MenuBar: true, RouterLink: { props: ["to"], template: '<a :href="to"><slot /></a>' } } },
    });
    await flushPromises();
    expect(load).toHaveBeenCalledWith("movie", 42, expect.any(String), expect.any(AbortSignal));
    expect(view.get(".aspect-2\\/3").find("[aria-hidden=true] svg").exists()).toBe(true);
    expect(view.get("h1").text()).toBe("Test");
    expect(view.get("a").attributes("href")).toBe("/people/13");
    expect(view.get("button").element.disabled).toBe(true);
    expect(view.get("button").text()).toBe("Unavailable");
    expect(view.get('button[aria-pressed="false"]').attributes("disabled")).toBeUndefined();
    view.unmount();
    load.mockRestore();
});

it("uses the status from the remote series detail on its poster", async () => {
    const load = vi.spyOn(reader, "remoteDetail").mockResolvedValue({
        title: "Test",
        kind: "series",
        series_status: "ended",
        year: 2005,
        duration_seconds: null,
        overview: null,
        tagline: null,
        metadata_locale: "fr-FR",
        age_rating: null,
        genres: [],
        credits: [],
        trailer: null,
        poster_url: "/poster.jpg",
        backdrop_url: null,
        tmdb_score: null,
        tmdb_vote_count: null,
    });
    const view = mount(RemoteDetailView, {
        global: { stubs: { MenuBar: true, RouterLink: true } },
    });
    await flushPromises();
    expect(view.get('img[src="/poster.jpg"]').element.parentElement?.textContent).toContain("items.seriesStatus.ended");
    await view.get('img[src="/poster.jpg"]').trigger("error");
    const poster = view.get(".aspect-2\\/3");
    expect(poster.find("img").exists()).toBe(false);
    expect(poster.find("[aria-hidden=true] svg").exists()).toBe(true);
    expect(poster.text()).toContain("items.seriesStatus.ended");
    view.unmount();
    load.mockRestore();
});
