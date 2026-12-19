import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { community } from "@/api/client";
import AnnouncementPanel from "@/components/AnnouncementPanel.vue";

vi.mock("@/composables/useActivity", async () => ({ communityRevision: (await import("vue")).ref(0) }));
vi.mock("@/api/client", () => ({
    community: {
        manage: async () => [
            {
                id: 8,
                kind: "info",
                starts: 1000,
                title: "News",
                message: "Hello",
                archived: true,
                recipients: [],
                seen_by: {},
            },
        ],
        accounts: async () => [],
        publish: vi.fn(),
    },
}));

it.each([
    ["edit", true, 8],
    ["copy", false, undefined],
] as const)("preserves archive state only for edits (%s)", async (action, archived, id) => {
    const panel = mount(AnnouncementPanel, {
        global: {
            mocks: { $t: (key: string) => key },
            stubs: { ModalDialog: { template: "<div><slot /></div>" } },
        },
    });
    await flushPromises();
    const button = panel.findAll("article button").find((b) => b.text() === `community.${action}`);
    await button!.trigger("click");
    await panel.get("form").trigger("submit");
    expect(community.publish).toHaveBeenLastCalledWith(expect.objectContaining({ archived }), id);
    panel.unmount();
});
