import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { libraries, recommendationRows, serverLogs } from "@/api/client";
import LibraryList from "@/components/LibraryList.vue";
import ServerLogsPanel from "@/components/ServerLogsPanel.vue";

vi.mock("@/api/client", () => ({
    libraries: { getAllLibraries: vi.fn(), reorder: vi.fn() },
    recommendationRows: { getLibraryRows: vi.fn().mockResolvedValue([]), reorder: vi.fn() },
    serverLogs: { getLogs: vi.fn(), getConfig: vi.fn() },
}));

it("warns about unmatched episodes and nested folders but ignores sibling prefixes", async () => {
    vi.mocked(libraries.getAllLibraries).mockResolvedValue(
        ["/media/test/", "/media/test/film", "/media/test2"].map((path, id) => ({
            id,
            path,
            enabled: true,
            name: String(id),
            library_type: "movie",
            scan_error_count: id ? 0 : 1,
            scan_issues: [{ path: "/media/test/bad.mkv", error: "ffprobe timed out" }],
            suspected_episodes: id ? 0 : 25,
        })) as never,
    );
    const view = mount(LibraryList);
    await flushPromises();
    const rows = view.findAll("article");
    const path = rows[0].get('[dir="rtl"]');
    expect(path.attributes("title")).toBe("/media/test/");
    expect(path.get('bdi[dir="ltr"]').text()).toBe("/media/test/");
    expect(rows[0].get("details").text()).toContain("/media/test/bad.mkv");
    expect(rows[0].get("details").text()).toContain("ffprobe timed out");
    expect(rows[1].find("details").exists()).toBe(false);
    expect(rows[0].text()).toContain("libraries.suspectedEpisodes");
    expect(rows[0].text()).toContain("libraries.nested");
    expect(rows[1].text()).not.toContain("libraries.nested");
    expect(rows[2].text()).not.toContain("libraries.suspectedEpisodes");
    view.unmount();
});

function logBatch(start: number, count: number, more = false) {
    const lines = Array.from({ length: count }, (_, i) => {
        const number = start + i;
        const text = `message ${number}`;
        return { number, text, message: text, before: String(number - 1), after: String(number) };
    });
    return { lines, end: String(start + count - 1), more, path: "", expired: false };
}

it("prepends older logs without moving the visible message and reloads discarded newer logs", async () => {
    vi.mocked(serverLogs.getConfig).mockResolvedValue({ levels: ["INFO"] } as never);
    const getLogs = vi.mocked(serverLogs.getLogs).mockReset();
    getLogs
        .mockResolvedValueOnce(logBatch(251, 2000, true))
        .mockResolvedValueOnce(logBatch(1, 250))
        .mockResolvedValueOnce(logBatch(2001, 250))
        .mockResolvedValueOnce(logBatch(3001, 250));
    const view = mount(ServerLogsPanel);
    await flushPromises();
    const viewport = view.get(".log-viewport");
    expect(view.findAll(".log-line").length).toBeLessThan(50);
    expect(view.text()).toContain("message 2250");
    expect(view.find(".return-live").exists()).toBe(false);
    viewport.element.scrollTop = 100;
    await viewport.trigger("scroll");
    await flushPromises();
    expect(getLogs.mock.calls[1][0]).toMatchObject({ cursor: "250", forward: false });
    expect(viewport.element.scrollTop).toBe(5100);
    expect(view.text()).toContain("message 256");
    expect((view.get('input[type="checkbox"]').element as HTMLInputElement).checked).toBe(false);
    viewport.element.scrollTop = 39600;
    await viewport.trigger("scroll");
    await flushPromises();
    expect(getLogs.mock.calls[2][0]).toMatchObject({ cursor: "2000", forward: true });
    expect(viewport.element.scrollTop).toBe(34600);
    expect(view.text()).toContain("message 1981");
    await view.get(".return-live").trigger("click");
    await flushPromises();
    expect(getLogs.mock.calls[3][0]).toMatchObject({ cursor: null, forward: false });
    expect(viewport.element.scrollTop).toBe(4600);
    expect(view.text()).toContain("message 3250");
    expect((view.get('input[type="checkbox"]').element as HTMLInputElement).checked).toBe(true);
    expect(view.find(".return-live").exists()).toBe(false);
    view.unmount();
});

it("debounces server search and follows only matching new logs until paused", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "setTimeout", "clearTimeout"] });
    vi.mocked(serverLogs.getConfig).mockResolvedValue({ levels: ["INFO"] } as never);
    const getLogs = vi.mocked(serverLogs.getLogs).mockReset();
    getLogs
        .mockResolvedValueOnce(logBatch(251, 250))
        .mockResolvedValueOnce(logBatch(1, 1))
        .mockResolvedValueOnce(logBatch(501, 1))
        .mockResolvedValueOnce(logBatch(601, 1));
    const view = mount(ServerLogsPanel);
    try {
        await flushPromises();
        const search = view.get('input[type="search"]');
        await search.setValue("mess");
        await search.setValue("message 1");
        expect(getLogs).toHaveBeenCalledTimes(1);
        await vi.advanceTimersByTimeAsync(300);
        expect(getLogs.mock.calls[1][0]).toMatchObject({ search: "message 1", cursor: null });
        expect(view.get(".log-line").text()).toContain("message 1");
        await vi.advanceTimersByTimeAsync(2000);
        expect(getLogs.mock.calls[2][0]).toMatchObject({ search: "message 1", cursor: "1", forward: true });
        expect(view.text()).toContain("message 501");
        const follow = view.get('input[type="checkbox"]');
        await follow.setValue(false);
        await vi.advanceTimersByTimeAsync(2000);
        expect(getLogs).toHaveBeenCalledTimes(3);
        await follow.setValue(true);
        await flushPromises();
        expect(view.text()).toContain("message 601");
    } finally {
        view.unmount();
        vi.useRealTimers();
    }
});

it("persists the selected library's entire row order on drop", async () => {
    vi.mocked(libraries.getAllLibraries).mockResolvedValue([
        { id: 8, name: "Movies", path: "/movies", type: "movie" },
    ] as never);
    vi.mocked(recommendationRows.getLibraryRows).mockResolvedValueOnce([
        { id: 4, name: "First" },
        { id: 5, name: "Second" },
    ] as never);
    const view = mount(LibraryList);
    await flushPromises();
    const rows = view.findAll('[draggable="true"]');
    await rows[0].trigger("dragstart");
    await rows[1].trigger("drop");
    await flushPromises();
    expect(recommendationRows.reorder).toHaveBeenCalledWith(8, [5, 4]);
    expect(view.get('[draggable="true"]').text()).toContain("Second");
    view.unmount();
});

it("reorders entire library cards, keeps selection and only publishes enabled links", async () => {
    const list = ["Films", "Hidden", "Shows"].map((name, id) => ({
        id: id + 1,
        path: "/" + name,
        name,
        enabled: id !== 1,
        library_type: "movie",
    }));
    vi.mocked(libraries.getAllLibraries).mockResolvedValue(list as never);
    const view = mount(LibraryList);
    await flushPromises();
    const cards = view.findAll("article");
    const grid = cards[0].element.closest("fieldset")?.parentElement;
    expect(grid?.style.getPropertyValue("--library-count")).toBe("3");
    const actions = cards[1].get("button[aria-expanded]");
    await actions.trigger("click");
    expect(document.body.querySelectorAll("fieldset[aria-label] > button")).toHaveLength(3);
    await actions.trigger("click");
    cards.forEach((card, index) => {
        vi.spyOn(card.element.closest("fieldset") as HTMLElement, "getBoundingClientRect").mockReturnValue(
            new DOMRect(index * 280, 0, 264, 170),
        );
    });
    vi.mocked(libraries.reorder).mockClear();
    await cards[0].trigger("dragstart");
    await cards[2].trigger("dragover");
    expect(cards[1].attributes("style")).toContain("translate(-280px");
    expect(cards[2].attributes("style")).toContain("translate(-280px");
    await cards[0].trigger("dragend");
    expect(cards[1].attributes("style") ?? "").not.toContain("translate");
    expect(libraries.reorder).not.toHaveBeenCalled();
    await cards[0].trigger("dragstart");
    await cards[2].trigger("dragover");
    await cards[2].trigger("drop");
    await flushPromises();
    expect(libraries.reorder).toHaveBeenCalledWith([2, 3, 1]);
    expect(view.emitted("librariesChange")?.at(-1)?.[0]).toEqual([list[2], list[0]]);
    expect(view.findAll("article")[2].get("[aria-pressed]").attributes("aria-pressed")).toBe("true");
    view.unmount();
});
