import { mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import VideoSurface from "@/components/player/VideoSurface.vue";
import { type BufferedVideo, bufferVideo, leaveBuffer, takeBuffer } from "@/services/playbackBuffer";

const owner = vi.hoisted(() => ({ session_id: "A" }));
vi.mock("@/services/accounts", () => ({ account: () => owner }));
vi.mock("@/api/client", () => ({ media: { getDirectStreamUrl: () => "/sample.mp4" } }));

it("hands the decoded element to the matching player only once, without reloading it", async () => {
    const options = {
        file: { id: 5 },
        detail: { id: 3 },
        grant: { id: "grant", media_access_token: "scoped" },
        owner: "A",
        token: "token",
        position: 12,
        tracks: { audio: 1 },
    } as BufferedVideo;
    const spy = vi.spyOn(document, "createElement");
    await bufferVideo(options, new AbortController().signal);
    const video = spy.mock.results.find((_, i) => spy.mock.calls[i][0] === "video")?.value;
    spy.mockRestore();
    expect(takeBuffer(5, 3, 12, { audio: 1 })).toBeUndefined();
    Object.defineProperty(video, "readyState", { value: 4 });
    owner.session_id = "B";
    expect(takeBuffer(5, 3, 12, { audio: 1 })).toBeUndefined();
    owner.session_id = "A";
    expect(takeBuffer(5, 3, 0, { audio: 1 })).toBeUndefined();
    expect(takeBuffer(5, 3, 12, { audio: 0 })).toBeUndefined();
    leaveBuffer("token");
    const prepared = takeBuffer(5, 3, 12, { audio: 1 });
    expect(prepared?.video).toBe(video);
    expect(takeBuffer(5, 3, 12, { audio: 1 })).toBeUndefined();
    const surface = mount(VideoSurface, {
        props: { prepared },
        attrs: { src: undefined, crossorigin: "anonymous", playsinline: true, preload: "auto" },
    });
    expect(surface.get("video").element).toBe(video);
    expect(video.currentTime).toBe(12);
    expect(video.getAttribute("src")).toBe("/sample.mp4");
    surface.unmount();
});
