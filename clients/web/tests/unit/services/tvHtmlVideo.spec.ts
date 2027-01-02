import { expect, it, vi } from "vitest";
import { engine } from "@/tv/htmlVideo";

const hls = vi.hoisted(() => ({
    configure: vi.fn(),
    attach: vi.fn(),
    load: vi.fn(),
    destroy: vi.fn(),
    listen: vi.fn(),
}));

vi.mock("hls.js", () => ({
    default: class {
        static isSupported = () => true;
        static Events = { ERROR: "error" };
        constructor(options: unknown) {
            hls.configure(options);
        }
        on = hls.listen;
        loadSource = hls.load;
        attachMedia = hls.attach;
        destroy = hls.destroy;
    },
}));

it("routes packaged TV HLS through MediaSource and releases it before direct playback", () => {
    const video = document.createElement("video");
    video.play = vi.fn(async () => {});
    video.load = vi.fn();
    const events = { time: vi.fn(), end: vi.fn(), error: vi.fn(), buffering: vi.fn() };
    const player = engine(video, { enableWorker: false, lowLatencyMode: false });
    const url = "https://media.test/playlist.m3u8?media_token=offline";
    player.open(url, 0, false, events, true);
    expect(hls.configure).toHaveBeenCalledWith({ enableWorker: false, lowLatencyMode: false, startPosition: 0 });
    expect(hls.load).toHaveBeenCalledWith(url);
    expect(hls.attach).toHaveBeenCalledWith(video);
    expect(video.play).toHaveBeenCalledOnce();
    const error = hls.listen.mock.calls[0][1];
    error("error", { fatal: false });
    expect(events.error).not.toHaveBeenCalled();
    player.open("https://media.test/movie.mkv", 3, true, { ...events }, false);
    expect(hls.destroy).toHaveBeenCalledOnce();
    error("error", { fatal: true });
    expect(events.error).not.toHaveBeenCalled();
    expect(video.currentTime).toBe(3);
    expect(video.play).toHaveBeenCalledOnce();
    player.close();
});
