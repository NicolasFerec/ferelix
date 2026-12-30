import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ref } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";
import { auth, items, media } from "@/api/client";
import CustomVideoPlayer from "@/components/CustomVideoPlayer.vue";
import PlayerView from "@/views/PlayerView.vue";

const preference = vi.hoisted(() => ({ autoplay: true }));
vi.mock("@/api/client", () => ({
    auth: { getPlaybackPreferences: vi.fn(async () => ({ autoplay_next_episode: preference.autoplay })) },
    items: { artworkUrl: (path?: string) => path, get: vi.fn(), forFile: vi.fn(), continuation: vi.fn() },
    media: { getMediaFile: vi.fn() },
}));
vi.mock("@/composables/useUser", () => ({
    useUser: () => ({ user: ref({ autoplay_next_episode: preference.autoplay }), loadUser: vi.fn() }),
}));
vi.mock("@/components/CustomVideoPlayer.vue", () => ({
    default: {
        props: [
            "mediaFile",
            "itemId",
            "continuationFromItemId",
            "initialPositionSeconds",
            "restoreState",
            "initialAudioStreamIndex",
            "initialSubtitleStreamIndex",
        ],
        emits: ["ended", "activity", "close", "restore"],
        template:
            '<div class="fake-player"><slot name="heading" /><slot name="transport" /><slot name="overlay" /></div>',
    },
}));
let wrapper: VueWrapper | undefined;
beforeEach(() => {
    vi.resetAllMocks();
    vi.useFakeTimers();
    preference.autoplay = true;
    vi.mocked(media.getMediaFile).mockImplementation(async (id) => ({ id, item_id: id === 1 ? 11 : 12 }) as never);
    vi.mocked(items.get).mockImplementation(
        async (id) =>
            ({
                id,
                kind: "episode",
                title: `Episode ${id}`,
                series_preview: { title: "Happy!" },
                season_number: 1,
                episode_number: id - 10,
                playable_file_id: id === 11 ? 1 : 2,
                series_id: 10,
                parent_id: 20,
            }) as never,
    );
    vi.mocked(items.continuation).mockResolvedValue({
        status: "ready",
        item: {
            id: 12,
            title: "Second episode",
            season_number: 2,
            episode_number: 1,
            poster_url: "/still.jpg",
            series_id: 10,
            parent_id: 20,
        },
        media_file_id: 2,
        position_seconds: 1200,
    } as never);
});
afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    vi.useRealTimers();
});
async function open() {
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [
            { path: "/player/:id", name: "player", component: PlayerView },
            { path: "/items/:id", name: "item-detail", component: { template: "<div/>" } },
        ],
    });
    await router.push("/player/1?item=11&audio=4&subtitle=-1&returnTo=/items/11");
    const view = mount(PlayerView, { global: { plugins: [router] } });
    wrapper = view;
    await flushPromises();
    return { view, router };
}
it("shows the series and episode in the player heading", async () => {
    const { view } = await open();
    expect(view.get("h1").text()).toBe("Happy!");
    expect(view.get("p").text()).toContain("Episode 11");
});

it("shows the film title without an episode line", async () => {
    vi.mocked(items.get).mockResolvedValueOnce({ id: 11, kind: "movie", title: "Matrix" } as never);
    const { view } = await open();
    expect(view.get("h1").text()).toBe("Matrix");
    expect(view.find("p").exists()).toBe(false);
});

it("previews the next episode without starting the ten second countdown until ended", async () => {
    const { view, router } = await open();
    await vi.advanceTimersByTimeAsync(20000);
    expect(router.currentRoute.value.params.id).toBe("1");
    expect(view.find("section").exists()).toBe(false);
    expect(view.get('button[aria-label="items.nextEpisode"]').attributes("title")).toContain("Second episode");
    view.getComponent(CustomVideoPlayer).vm.$emit("ended");
    await flushPromises();
    expect(items.continuation).toHaveBeenCalledWith(11, "next", expect.any(AbortSignal));
    await vi.advanceTimersByTimeAsync(9999);
    expect(router.currentRoute.value.params.id).toBe("1");
    await vi.advanceTimersByTimeAsync(1);
    await flushPromises();
    expect(router.currentRoute.value.params.id).toBe("2");
    expect(router.currentRoute.value.query).toEqual({
        item: "12",
        position: "1200",
        continuationFrom: "11",
        returnTo: "/items/11",
    });
    expect(view.getComponent(CustomVideoPlayer).props()).toMatchObject({
        itemId: 12,
        initialPositionSeconds: 1200,
        continuationFromItemId: 11,
    });
});
it.each(["missing", "upcoming", "unknown_order", "complete"])(
    "does not autoplay or skip a %s next episode",
    async (status) => {
        vi.mocked(items.continuation).mockResolvedValue({
            status,
            item: { id: -4, remote: true, title: "Unavailable", episode_number: 3, series_id: 10, parent_id: 21 },
            media_file_id: null,
            position_seconds: 0,
        } as never);
        const { view, router } = await open();
        view.getComponent(CustomVideoPlayer).vm.$emit("ended");
        await flushPromises();
        await vi.advanceTimersByTimeAsync(20000);
        expect(router.currentRoute.value.params.id).toBe("1");
        expect(view.find('button[aria-label="items.nextEpisode"]').exists()).toBe(false);
        expect(view.text()).toContain(`items.continuation.${status}`);
        expect(view.find("section a").exists()).toBe(false);
        expect(view.find(".button-primary").exists()).toBe(false);
    },
);
it("keeps a manual next action when autoplay is disabled", async () => {
    preference.autoplay = false;
    const { view, router } = await open();
    view.getComponent(CustomVideoPlayer).vm.$emit("ended");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(20000);
    expect(router.currentRoute.value.params.id).toBe("1");
    await view.get(".button-primary").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.params.id).toBe("2");
});
it("offers only Play now and Back, which exits without autoplay", async () => {
    const { view, router } = await open();
    view.getComponent(CustomVideoPlayer).vm.$emit("ended");
    await flushPromises();
    expect(view.get("section h2").text()).toBe("Second episode");
    expect(view.get("section img").attributes("src")).toBe("/still.jpg");
    expect(view.get("section").text()).toContain("Happy!");
    expect(view.get('section [role="timer"] circle:last-child').attributes("stroke-dasharray")).toBe("10 10");
    await vi.advanceTimersByTimeAsync(3000);
    expect(view.get('section [role="timer"] circle:last-child').attributes("stroke-dasharray")).toBe("7 10");
    expect(view.findAll("section button, section a").map((el) => el.text())).toEqual(["items.playNext", "Back"]);
    await view.get("section .button-secondary").trigger("click");
    await vi.advanceTimersByTimeAsync(10000);
    expect(router.currentRoute.value.path).toBe("/items/11");
});

it("ignores late continuation after a seek or replay action", async () => {
    let complete: (value: never) => void = () => {};
    vi.mocked(items.continuation).mockReturnValue(
        new Promise((resolve) => {
            complete = resolve;
        }),
    );
    const { view, router } = await open();
    view.getComponent(CustomVideoPlayer).vm.$emit("ended");
    await flushPromises();
    view.getComponent(CustomVideoPlayer).vm.$emit("activity");
    complete({ status: "ready", item: { id: 12 }, media_file_id: 2, position_seconds: 0 } as never);
    await flushPromises();
    await vi.advanceTimersByTimeAsync(15000);
    expect(router.currentRoute.value.params.id).toBe("1");
    expect(items.continuation).toHaveBeenCalledTimes(2);
    for (const call of vi.mocked(items.continuation).mock.calls) expect(call[2]?.aborted).toBe(true);
});
it("cancels an active countdown on close and on unmount", async () => {
    const { view, router } = await open();
    view.getComponent(CustomVideoPlayer).vm.$emit("ended");
    await flushPromises();
    view.getComponent(CustomVideoPlayer).vm.$emit("close");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(15000);
    expect(router.currentRoute.value.path).toBe("/items/11");
});

it("returns to the originating title when the next episode is unavailable", async () => {
    vi.mocked(items.continuation).mockResolvedValue({
        status: "missing",
        item: { id: 12, title: "Missing", series_id: 10, parent_id: 20 },
        media_file_id: null,
        position_seconds: 0,
    } as never);
    const { view, router } = await open();
    view.getComponent(CustomVideoPlayer).vm.$emit("ended");
    await flushPromises();
    await view.get("section .button-secondary").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/items/11");
});
it("respects autoplay disabled on another device since sign-in", async () => {
    vi.mocked(auth.getPlaybackPreferences).mockResolvedValueOnce({ autoplay_next_episode: false } as never);
    const { view, router } = await open();
    view.getComponent(CustomVideoPlayer).vm.$emit("ended");
    await flushPromises();
    expect(view.find('[role="timer"]').exists()).toBe(false);
    await vi.advanceTimersByTimeAsync(15000);
    expect(router.currentRoute.value.params.id).toBe("1");
});
it("recreates the player on bfcache restore and cancels a prior next-episode countdown", async () => {
    const { view, router } = await open();
    const oldPlayer = view.getComponent(CustomVideoPlayer);
    oldPlayer.vm.$emit("ended");
    await flushPromises();
    const state = { positionSeconds: 123, playing: false, audioStreamIndex: 2, subtitleStreamIndex: -1 };
    oldPlayer.vm.$emit("activity");
    oldPlayer.vm.$emit("restore", state);
    await flushPromises();
    const restored = view.getComponent(CustomVideoPlayer);
    expect(restored.vm === oldPlayer.vm).toBe(false);
    expect(restored.props("restoreState")).toEqual(state);
    await vi.advanceTimersByTimeAsync(15000);
    expect(router.currentRoute.value.params.id).toBe("1");
});

it("jumps from the toolbar without waiting for ended or enabling autoplay", async () => {
    preference.autoplay = false;
    const { view, router } = await open();
    await view.get('button[aria-label="items.nextEpisode"]').trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toContain("/player/2?");
    expect(router.currentRoute.value.query).toMatchObject({ item: "12", position: "1200", continuationFrom: "11" });
});
