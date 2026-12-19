import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { items, reader } from "@/api/client";
import StarRating from "@/components/StarRating.vue";
import TasteEditor from "@/components/TasteEditor.vue";
import ProfileView from "@/views/ProfileView.vue";

vi.mock("@/api/client", () => ({
    items: { setWatched: vi.fn() },
    reader: { search: vi.fn(), saveTastes: vi.fn(), tastes: vi.fn(), rate: vi.fn(), activity: vi.fn() },
}));
vi.mock("@/composables/useUser", () => ({ useUser: () => ({ user: { username: "Alex" } }) }));
const global = {
    stubs: { MenuBar: true, RouterLink: true, ModalDialog: { template: "<div><slot/><slot name='footer'/></div>" } },
};
afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.resetAllMocks();
});

it("rates in whole stars and clears the personal rating", async () => {
    vi.mocked(reader.rate).mockResolvedValueOnce(3).mockResolvedValueOnce(null);
    const view = mount(StarRating, { props: { itemId: 7, title: "Test", stars: 1.5 } });
    expect(view.findAll('[role="group"] button')).toHaveLength(5);
    expect(view.get('button[aria-pressed="true"]').attributes("aria-label")).toBe("Test · 2 out of 5");
    await view.get('button[aria-label="Test · 3 out of 5"]').trigger("click");
    await flushPromises();
    expect(reader.rate).toHaveBeenCalledWith(7, 3);
    await view.setProps({ stars: 3 });
    expect(view.findAll("button")).toHaveLength(5);
    const selected = view.get('button[aria-label="Test · 3 out of 5"]');
    expect(selected.attributes("title")).toBe("Clear my rating");
    await selected.trigger("click");
    await flushPromises();
    expect(reader.rate).toHaveBeenLastCalledWith(7, null);
    expect(view.emitted("saved")).toEqual([[3], [null]]);
    await view.setProps({ stars: null });
    expect(view.find('[aria-pressed="true"]').exists()).toBe(false);
    view.unmount();
});

it("clears a legacy half-star rating by clicking its displayed star", async () => {
    vi.mocked(reader.rate).mockResolvedValueOnce(null);
    const view = mount(StarRating, { props: { itemId: 7, title: "Test", stars: 4.5 } });
    await view.get('button[aria-label="Test · 5 out of 5"]').trigger("click");
    await flushPromises();
    expect(reader.rate).toHaveBeenLastCalledWith(7, null);
    view.unmount();
});

it("stages selections across searches without confusing movie and series identifiers", async () => {
    vi.useFakeTimers();
    const movie = { key: "tmdb:movie:1", title: "Film" };
    const series = { key: "tmdb:series:1", title: "TV" };
    vi.mocked(reader.search).mockResolvedValue({ titles: [movie, series], offline: false, has_more: false });
    const view = mount(TasteEditor, { global, props: { initial: { revision: 1, titles: [movie] } } });
    await view.get("input").setValue("TV");
    await vi.advanceTimersByTimeAsync(350);
    await view.get("button[aria-pressed=false]").trigger("click");
    await view.get("button[aria-current=true] + button").trigger("click");
    await flushPromises();
    expect(view.findAll("button[aria-pressed=true]")).toHaveLength(2);
    expect(reader.saveTastes).not.toHaveBeenCalled();
    await view.get("button[aria-pressed=true]").trigger("click");
    await view.get(".button-primary").trigger("click");
    expect(reader.saveTastes).toHaveBeenCalledWith({ revision: 1, titles: [series] });
    view.unmount();
});

it("confirms progress removal separately from deleting a rating", async () => {
    const item = { id: 5, title: "Example", kind: "movie", state_revision: 3 };
    vi.mocked(reader.tastes).mockResolvedValue({ revision: 0, titles: [] });
    vi.mocked(reader.activity).mockResolvedValue(
        ["partial", "rating"].map((kind) => ({ kind, item, date: "2026-03-01T10:00:00Z" })) as never,
    );
    const view = mount(ProfileView, { global });
    await flushPromises();
    await view.findAll("button.button-icon")[0].trigger("click");
    expect(items.setWatched).not.toHaveBeenCalled();
    await view.findAll("button.button-primary").at(-1)?.trigger("click");
    await flushPromises();
    expect(items.setWatched).toHaveBeenCalledWith(5, false, 3);
    expect(reader.rate).not.toHaveBeenCalled();
    await view.findAll("button.button-icon")[1].trigger("click");
    await view.findAll("button.button-primary").at(-1)?.trigger("click");
    await flushPromises();
    expect(reader.rate).toHaveBeenCalledWith(5, null);
    expect(items.setWatched).toHaveBeenCalledTimes(1);
    view.unmount();
});

it("loads trends immediately and follows the scroll sentinel through filtered pages", async () => {
    let intersect = () => {};
    vi.stubGlobal(
        "IntersectionObserver",
        class {
            constructor(callback: (entries: { isIntersecting: boolean }[]) => void) {
                intersect = () => callback([{ isIntersecting: true }]);
            }
            observe() {}
            disconnect() {}
        },
    );
    const movie = { key: "tmdb:movie:1", title: "Film" };
    const series = { key: "tmdb:series:1", title: "TV" };
    vi.mocked(reader.search)
        .mockResolvedValueOnce({ titles: [movie], offline: false, has_more: true })
        .mockResolvedValueOnce({ titles: [], offline: false, has_more: true })
        .mockResolvedValueOnce({ titles: [movie, series], offline: false, has_more: false });
    const view = mount(TasteEditor, { global, props: { initial: { revision: 0, titles: [] } } });
    await flushPromises();
    expect(view.get("button[aria-pressed=false]").text()).toContain("Film");
    intersect();
    intersect();
    await flushPromises();
    intersect();
    await flushPromises();
    expect(reader.search).toHaveBeenCalledTimes(3);
    expect(reader.search).toHaveBeenLastCalledWith("", "en", expect.anything(), 3, "all");
    expect(view.findAll("button[aria-pressed=false]")).toHaveLength(2);
    view.unmount();
});

it("restarts discovery at page one and keeps mixed selections when filtering", async () => {
    const movie = { key: "tmdb:movie:1", title: "Film" };
    const series = { key: "tmdb:series:1", title: "TV" };
    vi.mocked(reader.search).mockResolvedValue({ titles: [series], offline: false, has_more: false });
    const view = mount(TasteEditor, { global, props: { initial: { revision: 1, titles: [movie, series] } } });
    await flushPromises();
    await view.get("select").setValue("series");
    await flushPromises();
    expect(reader.search).toHaveBeenLastCalledWith("", "en", expect.anything(), 1, "series");
    await view.get("button[aria-current=true] + button").trigger("click");
    expect(view.get("button[aria-pressed=true]").text()).toContain("TV");
    await view.get("select").setValue("movie");
    expect(view.get("button[aria-pressed=true]").text()).toContain("Film");
    await view.get(".button-primary").trigger("click");
    expect(reader.saveTastes).toHaveBeenCalledWith({ revision: 1, titles: [movie, series] });
    view.unmount();
});

it("refreshes favorites after a rating correction without reloading the profile", async () => {
    const item = { id: 5, title: "Example", kind: "movie" };
    vi.mocked(reader.tastes)
        .mockResolvedValueOnce({ revision: 1, titles: [] })
        .mockResolvedValueOnce({ revision: 2, titles: [{ key: "tmdb:movie:42", title: "Example" }] })
        .mockResolvedValueOnce({ revision: 3, titles: [] });
    vi.mocked(reader.activity).mockResolvedValue([
        { kind: "rating", item, stars: 4, date: "2026-03-01T10:00:00Z" },
    ] as never);
    vi.mocked(reader.rate).mockResolvedValueOnce(5).mockResolvedValueOnce(3);
    const view = mount(ProfileView, { global });
    await flushPromises();
    const help = () => view.findAll("section:first-of-type h2 ~ p");
    expect(help()).toHaveLength(2);
    expect(view.find('p[title="Example"]').exists()).toBe(false);
    await view.get('button[aria-label="Example · 5 out of 5"]').trigger("click");
    await flushPromises();
    expect(view.get('p[title="Example"]').text()).toBe("Example");
    expect(help()).toHaveLength(0);
    await view.get('button[aria-label="Example · 3 out of 5"]').trigger("click");
    await flushPromises();
    expect(help()).toHaveLength(2);
    view.unmount();
});

it("allows adding another title after 250 manual favorites", async () => {
    const titles = Array.from({ length: 250 }, (_, index) => ({ key: `tmdb:movie:${index + 1}`, title: "Movie" }));
    const extra = { key: "tmdb:series:1", title: "Series" };
    vi.mocked(reader.search).mockResolvedValue({ titles: [extra], offline: false, has_more: false });
    const view = mount(TasteEditor, { global, props: { initial: { revision: 1, titles } } });
    await flushPromises();
    await view.get("button[aria-pressed=false]").trigger("click");
    await view.get(".button-primary").trigger("click");
    expect(reader.saveTastes).toHaveBeenCalledWith({ revision: 1, titles: [...titles, extra] });
    view.unmount();
});

it("links the profile header to the account settings", async () => {
    vi.mocked(reader.tastes).mockResolvedValue({ revision: 0, titles: [] });
    vi.mocked(reader.activity).mockResolvedValue([]);
    const view = mount(ProfileView, {
        global: { stubs: { MenuBar: true, RouterLink: { props: ["to"], template: '<a :href="to"><slot/></a>' } } },
    });
    await flushPromises();
    expect(view.get("header h1").text()).toBe("Alex");
    expect(view.get("header").text()).not.toContain("My profile");
    expect(view.get('header a[href="/settings"]').text()).toBe("Edit");
    view.unmount();
});
