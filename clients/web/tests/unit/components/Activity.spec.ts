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
        {
            global: {
                components: { RouterLink: { props: ["to"], template: '<a :href="to" @click.prevent><slot /></a>' } },
                stubs: { teleport: true },
            },
        },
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

it("moves the dash along the same ring and switches to measured progress", async () => {
    const { wrapper, send } = setup();
    const task = scan.tasks[0];
    await send({ ...scan, tasks: [{ ...task, processed: null, total: null }] });
    const [track, arc] = wrapper.findAll("button circle");
    for (const attr of ["cx", "cy", "r"]) expect(arc.attributes(attr)).toBe(track.attributes(attr));
    expect(arc.attributes("transform")).toBeUndefined();
    expect(arc.classes()).toContain("activity-arc");
    expect(arc.attributes("pathLength")).toBe("100");
    expect(arc.attributes("stroke-dasharray")).toBe("28 72");
    await wrapper.get("button").trigger("click");
    for (const processed of [0, 3, 5]) {
        await send({ ...scan, tasks: [{ ...task, processed }] });
        const progress = wrapper.get("button [stroke-dasharray]");
        expect(progress.classes()).not.toContain("activity-arc");
        expect(progress.attributes("stroke-dasharray")).toBe(`${processed * 10} 100`);
        expect(wrapper.get("section").text()).toContain(`${processed * 10} %`);
    }
    wrapper.unmount();
});

it("weights analysis queues by files and lists active titles per worker", async () => {
    const { wrapper, send } = setup();
    const series = { file_id: 5, item_id: 42, season_id: 51, title: "Outlander", season: 8, episodes: [1, 2, 3, 7] };
    const intro = {
        ...scan.tasks[1],
        id: "segment_intro",
        name_key: "activity.segment_intro",
        count: 1,
        targets: [series],
        processed: 10584,
        total: 30587,
    };
    const credits = {
        ...intro,
        id: "segment_credits",
        name_key: "activity.segment_credits",
        processed: 8421,
        total: 34210,
        count: 2,
        targets: [
            { ...series, item_id: 78, episodes: [7], episode_title: "The Proof" },
            { file_id: 8, title: "Coraline", episodes: [] },
        ],
    };
    await send({ ...scan, tasks: [intro, credits] });
    await wrapper.get("button").trigger("click");
    expect(wrapper.text()).toContain("Outlander");
    expect(wrapper.text()).toContain("10,584 / 30,587");
    expect(wrapper.text()).toContain("34.6 %");
    expect(wrapper.text()).toContain("8,421 / 34,210");
    expect(wrapper.text()).toContain("24.6 %");
    expect(wrapper.get("header").text()).toContain("29.3 %");
    expect(wrapper.text()).not.toContain("Episodes");
    expect(wrapper.text()).toContain("Season 8 · Episode 7");
    expect(wrapper.get('a[href="/items/42?season=51"]').text()).toContain("Season 8");
    expect(wrapper.get('a[href="/items/78"]').text()).toBe("Outlander · Season 8 · Episode 7");
    expect(wrapper.text()).not.toContain("The Proof");
    expect(wrapper.text()).toContain("Coraline");
    expect(wrapper.findAll('[role="progressbar"]')).toHaveLength(2);
    await send({ ...scan, tasks: [intro] });
    expect(wrapper.get("header").text()).toContain("34.6 %");
    expect(wrapper.text()).not.toContain("Coraline");
    expect(wrapper.text()).not.toContain("The Proof");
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
    expect(wrapper.text()).toContain("2 / 4");
    expect(wrapper.get("button").attributes("aria-label")).toContain("50 %");
    await send({ ...scan, tasks: [scan.tasks[0], thumbnails] });
    expect(wrapper.get("header").text()).toContain("35.7 %");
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

it("links each active session to the movie or episode and closes the panel on navigation", async () => {
    const { wrapper, send } = setup();
    await send({
        ...scan,
        tasks: [],
        stream_count: 3,
        streams: [
            { id: "a", file_id: 9, item_id: 12, title: "Coraline", episodes: [] },
            {
                id: "b",
                file_id: 10,
                item_id: 34,
                title: "Outlander",
                season: 8,
                episodes: [7],
                episode_title: "The Proof",
            },
            { id: "c", file_id: 11, title: "Trailer", episodes: [] },
        ],
    });
    await wrapper.get("button").trigger("click");
    expect(wrapper.get('a[href="/dashboard"]').exists()).toBe(true);
    expect(wrapper.get('a[href="/items/12"]').text()).toBe("Coraline");
    const link = wrapper.get('a[href="/items/34"]');
    expect(link.text()).toBe("Outlander · Season 8 · Episode 7");
    expect(wrapper.get("section").text()).toContain("Trailer");
    expect(wrapper.findAll('a[href^="/items/"]')).toHaveLength(2);
    await link.trigger("click");
    expect(wrapper.find("section").exists()).toBe(false);
    wrapper.unmount();
});
