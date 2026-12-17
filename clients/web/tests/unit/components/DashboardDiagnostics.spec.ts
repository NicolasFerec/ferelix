import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { libraries, serverLogs } from "@/api/client";
import LibraryList from "@/components/LibraryList.vue";
import ServerLogsPanel from "@/components/ServerLogsPanel.vue";

vi.mock("@/api/client", () => ({
    libraries: { getAllLibraries: vi.fn() },
    recommendationRows: {},
    serverLogs: { getLogs: vi.fn(), getConfig: vi.fn(), tail: vi.fn() },
}));

it("warns about unmatched episodes and nested folders but ignores sibling prefixes", async () => {
    vi.mocked(libraries.getAllLibraries).mockResolvedValue(
        ["/media/test/", "/media/test/film", "/media/test2"].map((path, id) => ({
            id,
            path,
            enabled: true,
            name: String(id),
            library_type: "movie",
            suspected_episodes: id ? 0 : 25,
        })) as never,
    );
    const view = mount(LibraryList);
    await flushPromises();
    const rows = view.findAll("tbody tr");
    expect(rows[0].text()).toContain("libraries.suspectedEpisodes");
    expect(rows[0].text()).toContain("libraries.nested");
    expect(rows[1].text()).not.toContain("libraries.nested");
    expect(rows[2].text()).not.toContain("libraries.suspectedEpisodes");
    view.unmount();
});

it("limits rendered history while still searching older messages", async () => {
    vi.mocked(serverLogs.getConfig).mockResolvedValue({ levels: ["INFO"] } as never);
    const lines = Array.from({ length: 510 }, (_, i) => {
        const text = i === 3 ? "metadata job" : "metadata jitter observed";
        return { number: i + 1, text, message: text, level: "INFO" };
    });
    vi.mocked(serverLogs.getLogs).mockResolvedValue({ lines, next_offset: 1, path: "", truncated: false });
    const view = mount(ServerLogsPanel);
    await flushPromises();
    expect(view.text()).not.toContain("metadata job");
    expect(view.text()).toContain("metadata jitter observed");
    await view
        .findAll("button")
        .find((b) => b.text() === "Previous")
        ?.trigger("click");
    expect(view.findAll(".grid")).toHaveLength(250);
    await view.get('input[type="search"]').setValue("metadata job");
    expect(view.findAll(".grid")).toHaveLength(1);
    expect(view.get(".grid").text()).toContain("metadata job");
    view.unmount();
});
