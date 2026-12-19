import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { community, type IssuePage, reportTargets } from "@/api/client";
import IssueDialog from "@/components/IssueDialog.vue";
import MediaIssues from "@/components/MediaIssues.vue";

vi.mock("@/api/client", () => ({
    community: { page: vi.fn(), respond: vi.fn(), create: vi.fn() },
    reportTargets: vi.fn(),
}));
const global = {
    mocks: { $t: (key: string) => key },
    stubs: { ModalDialog: { template: "<div><slot /></div>" }, RouterLink: true },
};
const page: IssuePage = {
    reasons: { audio: ["delay", "missing"], subtitles: ["missing"] },
    editions: [{ id: 2, label: "1080p", tracks: { audio: { "3": "French" }, subtitles: { "5": "English" } } }],
    issues: [
        {
            id: 4,
            item_id: 1,
            file_id: 2,
            generation: 1,
            category: "audio",
            reason: "delay",
            status: "open",
            title: "Episode",
            track: 3,
            label: "French",
            reply: "",
            position: 35,
            count: 1,
            comments: ["example"],
            updated: 0,
            expires: null,
        },
    ],
};
it("confirms the existing issue with the current position and track, without duplicating it", async () => {
    vi.mocked(community.page).mockResolvedValue(page);
    const dialog = mount(IssueDialog, {
        props: { itemId: 1, fileId: 2, audio: 3, position: 30, session: "test" },
        global,
    });
    await flushPromises();
    expect(dialog.text()).toContain("community.duplicate");
    await dialog.get(".button-primary").trigger("click");
    expect(community.respond).toHaveBeenCalledWith(
        4,
        expect.objectContaining({ position: 30, track: 3, file_id: 2, session_id: "test", generation: 1 }),
    );
    expect(community.create).not.toHaveBeenCalled();
    dialog.unmount();
});
it("switches category and submits the right track for the selected episode", async () => {
    vi.mocked(community.page).mockResolvedValue(page);
    vi.mocked(reportTargets).mockResolvedValue([{ id: 5, title: "S03E01" }]);
    const view = mount(MediaIssues, { props: { itemId: 8, container: true }, global });
    await flushPromises();
    await view.get("button.text-muted").trigger("click");
    await flushPromises();
    await view.get("select").setValue("5");
    await flushPromises();
    const dialog = view.getComponent(IssueDialog);
    const fields = dialog.findAll("select");
    expect(dialog.text()).not.toContain("community.edition");
    await fields[0]!.setValue("subtitles");
    await fields[2]!.setValue("5");
    await dialog.get("form").trigger("submit");
    expect(community.create).toHaveBeenCalledWith(
        expect.objectContaining({ item_id: 5, category: "subtitles", reason: "missing", track: 5 }),
    );
    view.unmount();
});

const versions: IssuePage = {
    ...page,
    reasons: { ...page.reasons, video: ["black"] },
    editions: [
        { id: 1, label: "4K", tracks: { video: { 1: "A", 4: "B" } } },
        { id: 2, label: "HD", tracks: { ...page.editions[0]!.tracks, video: { 0: "H264" } } },
    ],
};

it("keeps the playing file, preselects audio and subtitles and sends the only video track silently", async () => {
    vi.mocked(community.page).mockResolvedValue(versions);
    const dialog = mount(IssueDialog, {
        props: { itemId: 1, fileId: 2, audio: 3, subtitle: 5, position: 0 },
        global,
    });
    await flushPromises();
    expect(dialog.text()).not.toContain("community.edition");
    expect(dialog.findAll("select")[2]!.element.value).toBe("3");
    await dialog.get("select").setValue("subtitles");
    expect(dialog.findAll("select")[2]!.element.value).toBe("5");
    await dialog.get("select").setValue("video");
    expect(dialog.text()).not.toContain("community.track");
    await dialog.get("form").trigger("submit");
    expect(community.create).toHaveBeenCalledWith(expect.objectContaining({ file_id: 2, track: 0, category: "video" }));
    dialog.unmount();
});

it("offers multiple files on details and updates video choices on file change", async () => {
    vi.mocked(community.page).mockResolvedValue(versions);
    const dialog = mount(IssueDialog, { props: { itemId: 1 }, global });
    await flushPromises();
    expect(dialog.text()).toContain("community.edition");
    await dialog.findAll("select")[1]!.setValue("video");
    expect(dialog.text()).toContain("community.track");
    await dialog.get("select").setValue("2");
    expect(dialog.text()).not.toContain("community.track");
    dialog.unmount();
});
