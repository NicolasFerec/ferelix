import { mount } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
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
    await view.get("dialog button").trigger("click");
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
