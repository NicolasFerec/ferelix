import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { metadata } from "@/api/client";
import ItemCard from "@/components/ItemCard.vue";
import MediaCard from "@/components/MediaCard.vue";
import { useUser } from "@/composables/useUser";

vi.mock("@/api/client", () => ({
    items: { artworkUrl: () => null },
    media: { getThumbnailUrl: () => "/thumbnail" },
    metadata: {
        get: vi.fn(async () => ({
            kind: "movie",
            title: "Solaris",
            provider_ids: {},
            locked_fields: [],
            metadata_status: "needs_identification",
        })),
        providers: vi.fn(async () => ({ tmdb_configured: true })),
    },
}));
const global = {
    stubs: {
        RouterLink: { template: "<a><slot/></a>" },
        WatchStateMenu: true,
        ModalDialog: { props: ["label"], template: '<div role="dialog">{{label}}<slot/></div>' },
    },
};
const item = {
    watched: false,
    state_revision: 0,
    availability: "available",
    id: 42,
    title: "Solaris",
    kind: "movie",
    metadata_status: "needs_identification",
};
const selector = '[title="metadata.associationProblem"]';
it.each(["file", "item"])("opens the match dialog independently from the %s link for admins", async (kind) => {
    const user = useUser();
    user.clearUser();
    const view =
        kind === "file"
            ? mount(MediaCard, {
                  props: {
                      mediaFile: { ...item, id: 1, item_id: 42, item_kind: "movie", file_name: "Solaris.mkv" } as never,
                  },
                  global,
              })
            : mount(ItemCard, { props: { item: item as never }, global });
    expect(view.find(selector).exists()).toBe(false);
    user.updateUser({ is_admin: true } as never);
    await flushPromises();
    expect(view.get(selector).element.closest("a")).toBeNull();
    await view.get(selector).trigger("click");
    await flushPromises();
    expect(metadata.get).toHaveBeenCalledWith(42, expect.any(AbortSignal));
    expect(view.get('[role="dialog"]').text()).toContain("metadata.associate");
    expect(view.find("#metadata-query").exists()).toBe(true);
    view.unmount();
    user.clearUser();
});
