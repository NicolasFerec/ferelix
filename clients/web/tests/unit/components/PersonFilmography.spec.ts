import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { reader } from "@/api/client";
import PersonFilmography from "@/components/PersonFilmography.vue";

vi.mock("vue-router", async (original) => ({
    ...(await original<typeof import("vue-router")>()),
    useRoute: () => ({ fullPath: "/people/1" }),
}));

it("shows each work once per function, with role-specific labels and distinct local and TMDB links", () => {
    const view = mount(PersonFilmography, {
        props: {
            person: {
                name: "Ada",
                offline: false,
                available: [],
                works: [
                    {
                        key: "tmdb:movie:1",
                        item_id: 7,
                        title: "Local",
                        year: 2005,
                        credits: { cast: ["Alex"], crew: ["Director", "Producer"] },
                    },
                    {
                        key: "tmdb:series:1",
                        title: "Remote",
                        tmdb_score: 7.4,
                        credits: { cast: [] },
                        poster: "https://image.tmdb.org/t/p/w185/example.jpg",
                    },
                ],
            },
        },
        global: {
            stubs: { RouterLink: { name: "FilmographyLink", props: ["to"], template: '<a :href="to"><slot /></a>' } },
        },
    });
    const rows = view.findAll("section");
    expect(rows).toHaveLength(2);
    expect(rows[0].text()).toContain("Alex");
    expect(rows[0].findAll("a")[1].text()).toContain("Remote");
    expect(rows[0].findAll("a")[1].text()).toContain("74%");
    expect(rows[0].get("img:not([alt=TMDB])").attributes("src")).toContain("/w342/");
    expect(rows[1].text()).toMatch(/Director|Réalisation/);
    expect(rows[1].text()).toMatch(/Producer|Production/);
    expect(rows[1].text()).not.toContain("Alex");
    expect(rows[1].text()).not.toContain("Remote");
    expect(rows[0].findAll("a")).toHaveLength(2);
    expect(rows[0].findAllComponents({ name: "FilmographyLink" })[1].props("to")).toMatchObject({
        name: "remote-detail",
        params: { kind: "series", id: "1" },
    });
    for (const row of rows) {
        expect(row.get("h2").attributes("id")).toBe(row.attributes("aria-labelledby"));
        expect(row.get("div.poster-grid").findAll("a")).toHaveLength(row.findAll("a").length);
        expect(row.find(".snap-x").exists()).toBe(false);
        expect(row.get("a").attributes("href")).toBe("/items/7");
    }
    view.unmount();
});

it("shows the type, score, character and crew job together on available titles", () => {
    const view = mount(PersonFilmography, {
        props: {
            person: {
                name: "Ada",
                offline: false,
                available: [
                    {
                        id: 7,
                        kind: "movie",
                        title: "Local",
                        year: 2005,
                        availability: "available",
                        watched: false,
                        watched_episode_count: 0,
                        state_revision: 0,
                        position_seconds: 0,
                        progress_percent: 0,
                        resume_active: false,
                        hierarchy_complete: true,
                        metadata_status: "ready",
                    },
                ],
                works: [
                    {
                        key: "tmdb:movie:1",
                        available_only: true,
                        item_id: 7,
                        title: "Local",
                        tmdb_score: 8.3,
                        credits: { cast: ["Alex"], crew: ["Director"] },
                    },
                ],
            },
        },
        global: { stubs: { RouterLink: { template: "<a><slot /></a>" }, WatchStateMenu: true } },
    });
    expect(view.findAll("section")).toHaveLength(1);
    expect(view.get("section").find(".snap-x .poster-tile").exists()).toBe(true);
    const row = view.get("section").text();
    expect(row).toContain("items.kind.movie");
    expect(row).toContain("83%");
    expect(row).toMatch(/Alex, (Director|Réalisation)/);
    view.unmount();
});

it("loads only visible remote series once across cast and crew, reusing local statuses", async () => {
    const load = vi.spyOn(reader, "seriesStatuses").mockResolvedValue({ "42": "returning" });
    const targets: Element[] = [];
    let show!: () => void;
    vi.stubGlobal(
        "IntersectionObserver",
        class {
            constructor(callback: (entries: { target: Element; isIntersecting: boolean }[]) => void) {
                show = () => callback(targets.map((target) => ({ target, isIntersecting: true })));
            }
            observe(target: Element) {
                targets.push(target);
            }
            unobserve() {}
            disconnect() {}
        },
    );
    try {
        const view = mount(PersonFilmography, {
            props: {
                person: {
                    name: "Ada",
                    offline: false,
                    available: [],
                    works: [
                        { key: "tmdb:movie:42", title: "Movie", credits: { cast: [] } },
                        { key: "tmdb:series:42", title: "Series", credits: { cast: [], crew: ["Director"] } },
                        {
                            key: "tmdb:series:43",
                            title: "Local",
                            item_id: 7,
                            series_status: "ended",
                            credits: { cast: [] },
                        },
                    ],
                },
            },
            global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
        });
        expect(load).not.toHaveBeenCalled();
        expect(view.text()).toContain("items.seriesStatus.ended");
        expect(targets).toHaveLength(2);
        show();
        await flushPromises();
        expect(load).toHaveBeenCalledExactlyOnceWith([42], expect.any(AbortSignal));
        expect(view.text().match(/items.seriesStatus.returning/g)).toHaveLength(2);
        view.unmount();
    } finally {
        vi.unstubAllGlobals();
        load.mockRestore();
    }
});

it.each(["movie", "series"])(
    "links an unavailable unassociated %s to its local detail without marking it playable",
    (kind) => {
        const view = mount(PersonFilmography, {
            props: {
                person: {
                    name: "Ada",
                    offline: false,
                    available: [],
                    works: [
                        { key: `local:${kind}:123`, title: "Detached", item_id: null, credits: { cast: ["Alex"] } },
                    ],
                },
            },
            global: { stubs: { RouterLink: { props: ["to"], template: '<a :href="to"><slot /></a>' } } },
        });
        expect(view.get("a").attributes("href")).toBe("/items/123");
        expect(view.text()).not.toContain("reader.onServer");
        view.unmount();
    },
);
