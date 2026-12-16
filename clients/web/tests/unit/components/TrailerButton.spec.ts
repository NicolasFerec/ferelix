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
