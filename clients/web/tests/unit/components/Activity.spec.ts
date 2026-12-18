import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { defineComponent, nextTick, ref } from "vue";
import { activity, type User } from "@/api/client";
import ActivityIndicator from "@/components/ActivityIndicator.vue";
import AnalysisBadge from "@/components/AnalysisBadge.vue";
import { useActivityConnection, useCatalogueRefresh } from "@/composables/useActivity";

vi.mock("@/api/client", () => ({ activity: { connect: vi.fn(), snapshot: vi.fn() } }));
vi.mock("vue-router", () => ({ useRoute: () => ({ fullPath: "/" }) }));

const scan = {
    revision: 1,
    manual_revision: 0,
    item_ids: [4],
    file_ids: [9],
    tasks: [
        { id: "scan", label: "Movies", name_key: "scan", processed: 3, total: 10, count: 1 },
        { id: "thumbnail", label: "Thumbnails", name_key: "thumbnail", processed: null, total: null, count: 2 },
    ],
};

function setup() {
    const user = ref<User | null>({ id: 1 } as User);
    const socket = { close: vi.fn() } as unknown as WebSocket;
    vi.mocked(activity.connect).mockReturnValue(socket);
    const refresh = vi.fn();
    const wrapper = mount(
        defineComponent({
            components: { ActivityIndicator, AnalysisBadge },
            setup() {
                useActivityConnection(user);
                useCatalogueRefresh(refresh);
            },
            template:
                '<ActivityIndicator/><AnalysisBadge :item-id="4"/><AnalysisBadge :file-id="9"/><AnalysisBadge :item-id="9"/>',
        }),
        { global: { stubs: { teleport: true } } },
    );
    async function send(data: unknown) {
        socket.onmessage?.(new MessageEvent("message", { data: JSON.stringify(data) }));
        await nextTick();
    }
    return { wrapper, user, socket, send, refresh };
}

afterEach(() => {
    vi.useRealTimers();
    vi.resetAllMocks();
});

it("shows only active cards, scan progress and indeterminate work until completion", async () => {
    vi.useFakeTimers();
    const { wrapper, send, refresh } = setup();
    expect(wrapper.find("button").exists()).toBe(true);
    expect(wrapper.find("circle").exists()).toBe(false);
    await send(scan);
    expect(wrapper.findAll('[role="status"]')).toHaveLength(2);
    await wrapper.get("button").trigger("click");
    expect(wrapper.text()).toContain("30 %");
    const bars = wrapper.findAll('[role="progressbar"]');
    expect(bars[0].attributes("aria-valuenow")).toBe("3");
    expect(bars[1].attributes("aria-valuenow")).toBeUndefined();
    await send({ ...scan, revision: 2 });
    await send({ revision: 3, tasks: [], file_ids: [], item_ids: [] });
    expect(wrapper.get("section").text()).toContain("activity.empty");
    expect(wrapper.find("circle").exists()).toBe(false);
    await vi.advanceTimersByTimeAsync(300);
    expect(refresh).toHaveBeenCalledTimes(1);
    wrapper.unmount();
});

it.each([0, 3])("replaces the spinner when progress becomes measurable at %i/10", async (processed) => {
    const { wrapper, send } = setup();
    const arc = () => wrapper.get("button [stroke-dasharray]");
    const task = scan.tasks[0];
    await send({ ...scan, tasks: [{ ...task, processed: null, total: null }] });
    const spinner = arc().element;
    expect(arc().classes()).toContain("motion-safe:animate-spin");

    await send({ ...scan, revision: 2, tasks: [{ ...task, processed }] });
    const progress = arc().element;
    expect(arc().classes()).not.toContain("motion-safe:animate-spin");
    expect(progress).not.toBe(spinner);
    expect(arc().attributes("stroke-dasharray")).toBe(`${processed * 10} 100`);

    await send({ ...scan, revision: 3, tasks: [{ ...task, processed: 5 }] });
    expect(arc().element).toBe(progress);
    expect(arc().attributes("stroke-dasharray")).toBe("50 100");
    wrapper.unmount();
});

it("falls back to HTTP and discards late updates after logout", async () => {
    const { wrapper, socket, user, send } = setup();
    vi.mocked(activity.snapshot).mockResolvedValue(scan);
    socket.onclose?.(new CloseEvent("close"));
    await flushPromises();
    expect(wrapper.find("button").exists()).toBe(true);
    user.value = null;
    await nextTick();
    await send(scan);
    expect(wrapper.find("button").exists()).toBe(true);
    expect(wrapper.find("circle").exists()).toBe(false);
    wrapper.unmount();
});

it("prioritizes manual updates over an already scheduled catalogue refresh", async () => {
    vi.useFakeTimers();
    const { wrapper, send, refresh } = setup();
    await send(scan);
    await send({ ...scan, revision: 2 });
    await vi.advanceTimersByTimeAsync(300);
    expect(refresh).toHaveBeenCalledTimes(1);
    await send({ ...scan, revision: 3 });
    await send({ ...scan, revision: 5, manual_revision: 4 });
    await vi.advanceTimersByTimeAsync(100);
    expect(refresh).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(5000);
    expect(refresh).toHaveBeenCalledTimes(2);
    wrapper.unmount();
});

it("keeps the menu open across idle, queued work and completion, weighting units across groups", async () => {
    const { wrapper, send } = setup();
    await wrapper.get("button").trigger("click");
    expect(wrapper.get("section").text()).toContain("activity.empty");
    const thumbnails = { ...scan.tasks[1], processed: 2, total: 4 };
    await send({ ...scan, tasks: [thumbnails] });
    expect(wrapper.text()).toContain("2/4 · 50 %");
    expect(wrapper.get("[stroke-dasharray]").attributes("stroke-dasharray")).toBe("50 100");
    await send({ ...scan, tasks: [scan.tasks[0], thumbnails] });
    expect(wrapper.get("header").text()).toContain("35 %");
    await send({ ...scan, tasks: [scan.tasks[0]] });
    expect(wrapper.get("header").text()).toContain("50 %");
    await send({ ...scan, tasks: [] });
    expect(wrapper.get("section").text()).toContain("activity.empty");
    await send(scan);
    expect(wrapper.get("header").text()).toContain("25 %");
    wrapper.unmount();
});

it("keeps the session count visible during background work and clears it after playback", async () => {
    const { wrapper, send } = setup();
    await send({ ...scan, stream_count: 2 });
    expect(wrapper.get("button").text()).toBe("2");
    await send({ ...scan, revision: 2, stream_count: 0 });
    expect(wrapper.get("button").text()).toBe("");
    wrapper.unmount();
});
