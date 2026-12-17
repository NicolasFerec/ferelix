import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { media } from "@/api/client";
import TrailerButton from "@/components/TrailerButton.vue";

const trailer = { site: "Vimeo", url: "https://vimeo.com/123", embed_url: "https://player.vimeo.com/video/123" };

beforeEach(() => {
    for (const name of ["showModal", "close"]) {
        Object.defineProperty(HTMLDialogElement.prototype, name, { value: vi.fn(), configurable: true });
    }
});

it("loads the hosted player only on request and unloads it on close", async () => {
    const view = mount(TrailerButton, {
        props: { title: "Test", trailer },
    });
    expect(view.find("iframe").exists()).toBe(false);
    await view.get("button").trigger("click");
    expect(view.get("iframe").attributes("src")).toContain("byline=0");
    expect(view.get("a").attributes("href")).toBe(trailer.url);
    expect(view.find(".controls-overlay").exists()).toBe(true);
    expect(view.find(".control-bar fieldset").exists()).toBe(false);
    await view.get('dialog button[aria-label="player.close"]').trigger("click");
    expect(view.find("iframe").exists()).toBe(false);
    view.unmount();
});

it("supports an external-only provider", () => {
    const view = mount(TrailerButton, { props: { title: "Test", trailer: { ...trailer, embed_url: null } } });
    expect(view.get("a").attributes("href")).toBe(trailer.url);
    expect(view.find("iframe").exists()).toBe(false);
    view.unmount();
});

const youtube = {
    site: "YouTube",
    url: "https://www.youtube.com/watch?v=8xx91zoASLY",
    embed_url: "https://www.youtube-nocookie.com/embed/8xx91zoASLY?autoplay=1",
};

afterEach(() => {
    Reflect.deleteProperty(HTMLDialogElement.prototype, "showModal");
    Reflect.deleteProperty(HTMLDialogElement.prototype, "close");
    vi.restoreAllMocks();
    vi.useRealTimers();
    document.body.replaceChildren();
});

it("requests fullscreen immediately and accepts playback events only from the active player", async () => {
    const fullscreen = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(HTMLDivElement.prototype, "requestFullscreen", { value: fullscreen, configurable: true });
    const view = mount(TrailerButton, { props: { title: "Test", trailer: youtube }, attachTo: document.body });
    try {
        await view.get("button").trigger("click");
        expect(fullscreen).toHaveBeenCalledOnce();
        const iframe = view.get("iframe").element as HTMLIFrameElement;
        const url = new URL(iframe.src);
        expect(url.searchParams.get("controls")).toBe("0");
        expect(url.searchParams.get("rel")).toBe("0");
        const ended = { source: iframe.contentWindow, data: JSON.stringify({ event: "onStateChange", info: 0 }) };
        window.dispatchEvent(new MessageEvent("message", { ...ended, origin: "https://example.org" }));
        window.dispatchEvent(new MessageEvent("message", { ...ended, origin: url.origin, source: window }));
        await view.vm.$nextTick();
        expect(view.find("iframe").exists()).toBe(true);
        window.dispatchEvent(new MessageEvent("message", { ...ended, origin: url.origin }));
        await view.vm.$nextTick();
        expect(view.find("iframe").exists()).toBe(false);
    } finally {
        Reflect.deleteProperty(HTMLDivElement.prototype, "requestFullscreen");
        view.unmount();
    }
});

it("keeps a working player when the controls handshake fails", async () => {
    vi.useFakeTimers();
    const view = mount(TrailerButton, { props: { title: "Test", trailer: youtube } });
    await view.get("button").trigger("click");
    await view.get("iframe").trigger("load");
    await vi.advanceTimersByTimeAsync(6100);
    expect(view.get("iframe").attributes("src")).not.toContain("controls=0");
    await view.get("dialog").trigger("cancel");
    expect(view.find("iframe").exists()).toBe(false);
    view.unmount();
});

it("plays a local trailer with the regular player from zero and closes on end", async () => {
    const getFile = vi.spyOn(media, "getMediaFile").mockResolvedValue({ id: 45 } as never);
    const view = mount(TrailerButton, {
        props: { title: "Test", trailer: { media_file_id: 45 } },
        global: {
            stubs: {
                CustomVideoPlayer: {
                    props: ["mediaFile", "initialPositionSeconds"],
                    template:
                        '<button class="end" @click="$emit(\'ended\')">{{mediaFile.id}}/{{initialPositionSeconds}}</button>',
                },
            },
        },
    });
    expect(getFile).not.toHaveBeenCalled();
    await view.get("button").trigger("click");
    await flushPromises();
    expect(getFile).toHaveBeenCalledExactlyOnceWith(45, expect.any(AbortSignal));
    expect(view.find("iframe").exists()).toBe(false);
    expect(view.get(".end").text()).toBe("45/0");
    await view.get(".end").trigger("click");
    expect(view.find("dialog").exists()).toBe(false);
    view.unmount();
});

it("fades the shared controls during playback and restores them on pointer activity", async () => {
    vi.useFakeTimers();
    const view = mount(TrailerButton, { props: { title: "Test", trailer }, attachTo: document.body });
    await view.get("button").trigger("click");
    const frame = view.get("iframe").element as HTMLIFrameElement;
    window.dispatchEvent(
        new MessageEvent("message", {
            source: frame.contentWindow,
            origin: "https://player.vimeo.com",
            data: { event: "play", data: { seconds: 1, duration: 42 } },
        }),
    );
    await view.vm.$nextTick();
    await vi.advanceTimersByTimeAsync(3100);
    const controls = view.get(".controls-overlay");
    expect(controls.text()).toContain("0:01 / 0:42");
    expect(controls.element.parentElement?.classList.contains("opacity-0")).toBe(true);
    await controls.trigger("pointermove");
    expect(controls.element.parentElement?.classList.contains("opacity-0")).toBe(false);
    view.unmount();
});

it("seeks from fullscreen with arrows and preserves a drag across YouTube time updates", async () => {
    const view = mount(TrailerButton, { props: { title: "Test", trailer: youtube }, attachTo: document.body });
    await view.get("button").trigger("click");
    const iframe = view.get("iframe").element as HTMLIFrameElement;
    const player = iframe.contentWindow!;
    const post = vi.spyOn(player, "postMessage").mockImplementation(() => {});
    const origin = new URL(iframe.src).origin;
    async function tick(currentTime: number) {
        window.dispatchEvent(
            new MessageEvent("message", {
                source: player,
                origin,
                data: JSON.stringify({ event: "infoDelivery", info: { currentTime, duration: 90, playerState: 1 } }),
            }),
        );
        await view.vm.$nextTick();
    }
    const screen = view.get("dialog > div");
    await tick(3);
    await screen.trigger("keydown", { key: "ArrowLeft" });
    await screen.trigger("keydown", { key: "ArrowRight" });
    await screen.trigger("keydown", { key: "ArrowRight" });
    await tick(84);
    await screen.trigger("keydown", { key: "ArrowRight" });
    await screen.trigger("keydown", { key: "ArrowLeft", altKey: true });
    await view.get(".volume-slider").trigger("keydown", { key: "ArrowLeft" });
    const slider = view.get<HTMLInputElement>(".progress-bar input");
    slider.element.value = "42";
    await slider.trigger("input");
    await tick(85);
    expect(slider.element.value).toBe("42");
    expect(view.text()).toContain("0:42 / 1:30");
    await slider.trigger("change");
    expect(post.mock.calls.map(([message]) => JSON.parse(message))).toEqual(
        [0, 10, 20, 90, 42].map((time) => ({ event: "command", func: "seekTo", args: [time, true] })),
    );
    view.unmount();
});

it("retains the last pre-metadata seek and requests unbuffered YouTube content once playback starts", async () => {
    const view = mount(TrailerButton, { props: { title: "Test", trailer: youtube }, attachTo: document.body });
    const frameOrigin = new URL(youtube.embed_url).origin;
    await view.get("button").trigger("click");
    const source = view.get("iframe").element.contentWindow!;
    const post = vi.spyOn(source, "postMessage").mockImplementation(() => {});
    const slider = view.get<HTMLInputElement>(".progress-bar input");
    async function update(info: object) {
        window.dispatchEvent(
            new MessageEvent("message", {
                source,
                origin: frameOrigin,
                data: JSON.stringify({ event: "infoDelivery", info }),
            }),
        );
        await view.vm.$nextTick();
    }
    expect(slider.element.disabled).toBe(false);
    await slider.setValue("0.4");
    await slider.setValue("0.8");
    await update({ playerState: 3, currentTime: 0, duration: 150, videoLoadedFraction: 0 });
    expect(post).not.toHaveBeenCalled();
    expect(slider.element.value).toBe("120");
    await update({ playerState: 1, currentTime: 0.01, duration: 150, videoLoadedFraction: 0.13 });
    await update({ playerState: 3, currentTime: 120 });
    expect(view.get('[role="status"]').attributes("aria-label")).toBeTruthy();
    await update({ playerState: 1, currentTime: 121 });
    expect(post).toHaveBeenCalledExactlyOnceWith(
        JSON.stringify({ event: "command", func: "seekTo", args: [120, true] }),
        frameOrigin,
    );
    expect(view.find('[role="status"]').exists()).toBe(false);
    expect(slider.element.value).toBe("121");
    view.unmount();
});

it("shows YouTube's buffered lead and drops stale fractions when seeking across gaps", async () => {
    const view = mount(TrailerButton, { props: { title: "Test", trailer: youtube }, attachTo: document.body });
    await view.get("button").trigger("click");
    const source = view.get("iframe").element.contentWindow!;
    async function update(info: object) {
        window.dispatchEvent(
            new MessageEvent("message", {
                source,
                origin: new URL(youtube.embed_url).origin,
                data: JSON.stringify({ event: "infoDelivery", info }),
            }),
        );
        await view.vm.$nextTick();
    }
    const buffer = () => view.get<HTMLElement>(".buffered-fill").element.style;
    await update({ playerState: 1, duration: 100, currentTime: 10, videoLoadedFraction: 0.25 });
    expect(buffer().left).toBe("10%");
    expect(buffer().width).toBe("15%");
    await update({ currentTime: 15 });
    expect(buffer().width).toBe("10%");
    const slider = view.get(".progress-bar input");
    await slider.setValue("80");
    expect(view.find(".buffered-fill").exists()).toBe(false);
    await update({ currentTime: 80, videoLoadedFraction: 0.95 });
    expect(buffer().left).toBe("80%");
    expect(buffer().width).toBe("15%");
    await slider.setValue("20");
    expect(view.find(".buffered-fill").exists()).toBe(false);
    await update({ currentTime: 20, videoLoadedFraction: 0.35 });
    expect(buffer().width).toBe("15%");
    view.unmount();
});
