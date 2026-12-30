import { flushPromises, mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { streams } from "@/api/client";
import StreamsPanel from "@/components/StreamsPanel.vue";
import { streamRevision } from "@/composables/useActivity";

vi.mock("@/api/client", () => ({
    streams: { getActiveStreams: vi.fn() },
    items: { artworkUrl: (url: string) => url },
}));
vi.mock("@/composables/useActivity", async () => {
    const { ref } = await import("vue");
    return { streamRevision: ref(1), runningTasks: ref([]) };
});

it("updates playback state on a stream event and keeps conversions visible with details closed", async () => {
    const session = {
        id: "test",
        username: "Alex",
        item_id: 41,
        last_heartbeat_at: "2026-12-29T21:41:22",
        series_title: "Happy!",
        title: "Pilot",
        poster_url: "/happy.webp",
        is_buffering: true,
        video: { source_label: "HEVC", target_label: "H264", decision: "Transcode", is_hardware: true },
        audio: { source_label: "EAC3", target_label: "AAC", decision: "Transcode" },
    };
    vi.mocked(streams.getActiveStreams)
        .mockResolvedValueOnce([session] as never)
        .mockResolvedValueOnce([{ ...session, is_buffering: false, is_paused: true }] as never);
    const view = mount(StreamsPanel, {
        global: { components: { RouterLink: { props: ["to"], template: '<a :href="to"><slot /></a>' } } },
    });
    try {
        await flushPromises();
        const card = view.get("article");
        expect(card.text()).toMatch(/buffering/i);
        expect(card.get('a[href="/items/41"]').text()).toContain("Happy!");
        expect(card.get("img").attributes("src")).toBe("/happy.webp");
        expect(card.get("details").attributes("open")).toBeUndefined();
        expect(card.get("details").text()).not.toContain("21:41:22");
        for (const codec of ["HEVC", "H264", "EAC3", "AAC"]) {
            expect(card.text()).toContain(codec);
            expect(card.get("details").text()).not.toContain(codec);
        }
        Object.assign(streamRevision, { value: 2 });
        await flushPromises();
        expect(card.text()).toMatch(/paused/i);
        expect(card.text()).not.toMatch(/buffering/i);
    } finally {
        view.unmount();
    }
});
