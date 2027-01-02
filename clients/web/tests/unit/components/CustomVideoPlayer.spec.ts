import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getAccessToken, media, playbackSessions } from "@/api/client";
import CustomVideoPlayer from "@/components/CustomVideoPlayer.vue";
import PlayerControls from "@/components/player/PlayerControls.vue";
import PlayerStatusOverlays from "@/components/player/PlayerStatusOverlays.vue";

import { buildPlaybackProfile } from "@/services/deviceProfile";

const hlsPlayers = vi.hoisted(
    () =>
        [] as Array<{
            source: string;
            destroyed: boolean;
            config: { xhrSetup: (xhr: XMLHttpRequest, url: string) => void };
            listeners: Map<string, (...args: unknown[]) => void>;
            recoverMediaError: () => void;
        }>,
);
vi.mock("hls.js", () => ({
    default: class {
        static isSupported = () => true;
        static Events = { MANIFEST_PARSED: "manifest", BUFFER_APPENDED: "buffer", ERROR: "error" };
        static ErrorTypes = { NETWORK_ERROR: "network", MEDIA_ERROR: "media" };
        source = "";
        destroyed = false;
        levels = [{}];
        listeners = new Map<string, (...args: unknown[]) => void>();
        constructor(public config: { xhrSetup: (xhr: XMLHttpRequest, url: string) => void }) {
            hlsPlayers.push(this);
        }
        on(event: string, callback: (...args: unknown[]) => void) {
            this.listeners.set(event, callback);
        }
        off(event: string) {
            this.listeners.delete(event);
        }
        loadSource(source: string) {
            this.source = source;
        }
        attachMedia() {
            this.listeners.get("manifest")?.();
        }
        startLoad() {}
        recoverMediaError = vi.fn();
        destroy() {
            this.destroyed = true;
        }
    },
}));
vi.mock("@/services/deviceProfile", () => ({
    buildPlaybackProfile: vi.fn(async () => ({ profile: {}, allowVideoStreamCopy: true })),
}));
vi.mock("@/api/client", () => ({
    getAccessToken: vi.fn(() => "token"),
    mediaSessionUrl: (value: string, access: { sessionId: string; token: string }) => {
        const url = new URL(value, window.location.origin);
        url.searchParams.delete("api_key");
        url.searchParams.set("session_id", access.sessionId);
        url.searchParams.set("media_token", access.token);
        return `${url.pathname}${url.search}`;
    },
    media: {
        getPlaybackInfo: vi.fn(),
        startRemux: vi.fn(),
        startAudioTranscode: vi.fn(),
        startTranscode: vi.fn(),
        stopHls: vi.fn(),
        getHlsStatus: vi.fn(),
        getHlsPlaylistUrl: (id: string) => `/hls/${id}/index.m3u8`,
        getDirectStreamUrl: vi.fn(() => "/direct"),
        getSubtitleUrl: () => "/subtitle",
    },
    playbackSessions: { create: vi.fn(), heartbeat: vi.fn(), end: vi.fn(), endKeepalive: vi.fn() },
}));

const original = { width: 1920, height: 1080, label: "Original", is_original: true };
const smaller = { width: 1280, height: 720, label: "720p", is_original: false };
const remuxSource = {
    PlayMethod: "DirectStream",
    TranscodingUrl: "/start",
    IsRemuxOnly: true,
    TranscodingType: "remux",
    AvailableResolutions: [original, smaller],
};
const audio = [
    { id: 1, stream_index: 1, codec: "aac", language: "eng", is_default: true },
    { id: 2, stream_index: 2, codec: "aac", language: "fra" },
    { id: 3, stream_index: 3, codec: "aac", language: "deu" },
];
const imageSubtitle = { id: 4, stream_index: 4, codec: "hdmv_pgs_subtitle", is_default: false, is_forced: false };
let wrapper: VueWrapper | undefined;
const jobs = new Map<string, { id: string; status: string; start_time: number }>();
let nextJob = 0;

beforeEach(() => {
    vi.resetAllMocks();
    hlsPlayers.length = 0;
    jobs.clear();
    nextJob = 0;
    vi.mocked(getAccessToken).mockReturnValue("token");
    vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, text: async () => "WEBVTT\n" }));
    URL.createObjectURL = vi.fn(() => "blob:subtitle");
    URL.revokeObjectURL = vi.fn();
    vi.mocked(playbackSessions.create).mockResolvedValue({
        id: "session",
        media_access_token: "playback-grant",
    } as never);
    vi.mocked(playbackSessions.heartbeat).mockResolvedValue({ kicked: false } as never);
    vi.mocked(playbackSessions.end).mockResolvedValue();
    vi.mocked(playbackSessions.endKeepalive).mockResolvedValue();
    vi.mocked(media.stopHls).mockResolvedValue();
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({ MediaSources: [remuxSource] } as never);
    for (const start of [media.startRemux, media.startAudioTranscode, media.startTranscode]) {
        vi.mocked(start).mockImplementation(async (_id, options) => {
            const job = { id: `job-${++nextJob}`, status: "running", start_time: options?.startTime ?? 0 };
            jobs.set(job.id, job);
            return job as never;
        });
    }
    vi.mocked(media.getHlsStatus).mockImplementation(async (id) => jobs.get(id) as never);
});

afterEach(async () => {
    wrapper?.unmount();
    wrapper = undefined;
    await flushPromises();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
});

async function openPlayer(
    extra = {},
    initialAudioStreamIndex?: number,
    realOverlays = false,
    initialVideoStreamIndex?: number,
    initialSubtitleStreamIndex?: number,
    realControls = false,
) {
    wrapper = mount(CustomVideoPlayer, {
        props: {
            mediaFile: { id: 1, duration: 3600, audio_tracks: audio, subtitle_tracks: [imageSubtitle], ...extra },
            initialAudioStreamIndex,
            initialVideoStreamIndex,
            initialSubtitleStreamIndex,
        },
        global: {
            stubs: { PlayerControls: !realControls, PlayerInfoPanel: true, PlayerStatusOverlays: !realOverlays },
        },
    });
    await flushPromises();
    return wrapper;
}

it("opens a prepared playlist without polling or showing transcode progress", async () => {
    vi.mocked(media.startRemux).mockResolvedValueOnce({
        id: "prepare-ready",
        status: "running",
        playlist_ready: true,
        start_time: 0,
    } as never);
    await openPlayer();
    expect(media.startRemux).toHaveBeenCalledOnce();
    expect(media.getHlsStatus).not.toHaveBeenCalled();
    expect(fetch).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: "HEAD" }));
    expect(hlsPlayers).toHaveLength(1);
});

it("removes burned subtitles by replacing the stream when subtitles are disabled", async () => {
    const player = await openPlayer();
    const controls = player.findComponent(PlayerControls);
    controls.vm.$emit("select-subtitle-track", imageSubtitle);
    await flushPromises();
    expect(media.startTranscode).toHaveBeenCalledTimes(1);
    controls.vm.$emit("select-subtitle-track", null);
    await flushPromises();
    expect(media.startRemux).toHaveBeenCalledTimes(2);
    expect(media.stopHls).toHaveBeenCalledWith("job-2");
});

it("keeps the absolute film position when switching from an offset HLS job to direct play", async () => {
    const player = await openPlayer({ user_view: { watched: false, duration_seconds: 3600, position_seconds: 600 } });
    const video = player.find("video");
    video.element.currentTime = 12;
    await video.trigger("timeupdate");
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ PlayMethod: "DirectPlay", DirectStreamUrl: "/direct" }],
    } as never);
    player.findComponent(PlayerControls).vm.$emit("select-resolution", original);
    await flushPromises();
    await video.trigger("loadedmetadata");
    expect(video.element.currentTime).toBe(612);
    expect(hlsPlayers.every((hls) => hls.destroyed)).toBe(true);
});

it("does not use direct fallback after the player closes during playback negotiation", async () => {
    let resolveInfo!: (value: never) => void;
    vi.mocked(media.getPlaybackInfo).mockReturnValue(
        new Promise((resolve) => {
            resolveInfo = resolve;
        }),
    );
    const player = await openPlayer();
    player.unmount();
    wrapper = undefined;
    resolveInfo({ MediaSources: [remuxSource] } as never);
    await flushPromises();
    expect(media.getDirectStreamUrl).not.toHaveBeenCalled();
    expect(media.startRemux).not.toHaveBeenCalled();
});

it("serializes rapid audio changes and only attaches the latest stream", async () => {
    const player = await openPlayer();
    let resolveJob!: (value: never) => void;
    vi.mocked(media.startRemux).mockReturnValueOnce(
        new Promise((resolve) => {
            resolveJob = resolve;
        }),
    );
    const controls = player.findComponent(PlayerControls);
    controls.vm.$emit("select-audio-track", audio[1]);
    await flushPromises();
    controls.vm.$emit("select-audio-track", audio[2]);
    await flushPromises();
    expect(media.startRemux).toHaveBeenCalledTimes(2);
    const staleJob = { id: "stale-job", status: "running", start_time: 0 };
    jobs.set(staleJob.id, staleJob);
    resolveJob(staleJob as never);
    await flushPromises();
    expect(media.startRemux).toHaveBeenCalledTimes(3);
    expect(media.stopHls).toHaveBeenCalledWith("stale-job");
    expect(hlsPlayers.at(-1)?.source).toBe("/hls/job-2/index.m3u8");
    expect(hlsPlayers.some((hls) => hls.source.includes("stale-job"))).toBe(false);
});

it("uses the playback grant for HLS even when the API access token has expired", async () => {
    await openPlayer();
    vi.mocked(getAccessToken).mockReturnValue("refreshed-token");
    const xhr = { open: vi.fn() };
    hlsPlayers[0].config.xhrSetup(xhr as unknown as XMLHttpRequest, "/hls/job-1/segment.ts?api_key=expired-token");
    expect(xhr.open).toHaveBeenCalledOnce();
    const requestUrl = new URL(xhr.open.mock.calls[0][1], window.location.origin);
    expect(requestUrl.searchParams.has("api_key")).toBe(false);
    expect(requestUrl.searchParams.get("media_token")).toBe("playback-grant");
    expect(requestUrl.searchParams.get("session_id")).toBe("session");
    xhr.open.mockClear();
    hlsPlayers[0].config.xhrSetup(xhr as unknown as XMLHttpRequest, "https://other.invalid/segment.ts");
    expect(xhr.open).not.toHaveBeenCalled();
});

it("keeps playback paused when replacing an audio stream", async () => {
    const player = await openPlayer();
    await player.find("video").trigger("pause");
    player.findComponent(PlayerControls).vm.$emit("select-audio-track", audio[1]);
    await flushPromises();
    hlsPlayers.at(-1)?.listeners.get("buffer")?.();
    expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
});

it("ignores callbacks from destroyed HLS instances", async () => {
    const player = await openPlayer();
    const previous = hlsPlayers[0];
    player.findComponent(PlayerControls).vm.$emit("select-audio-track", audio[1]);
    await flushPromises();
    previous.listeners.get("buffer")?.();
    previous.listeners.get("error")?.("error", { fatal: true, type: "network", response: { code: 410 } });
    expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
    expect(media.startRemux).toHaveBeenCalledTimes(2);
});

it("still handles HLS errors after a seek within the existing transcoded range", async () => {
    const player = await openPlayer();
    const hls = hlsPlayers[0];
    vi.mocked(media.getHlsStatus).mockResolvedValue({
        id: "job-1",
        status: "running",
        start_time: 0,
        transcoded_duration: 120,
    } as never);
    player.findComponent(PlayerControls).vm.$emit("seek", 30);
    await flushPromises();
    expect(media.startRemux).toHaveBeenCalledTimes(1);
    expect(player.find("video").element.currentTime).toBe(30);
    vi.spyOn(console, "error").mockImplementation(() => {});
    hls.listeners.get("error")?.("error", { fatal: true, type: "media" });
    expect(hls.recoverMediaError).toHaveBeenCalledOnce();
});

it("transcodes an incompatible selected audio track instead of copying DTS into HLS", async () => {
    const player = await openPlayer();
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ ...remuxSource, PlayMethod: "Transcode", TranscodingType: "audio-only", IsRemuxOnly: false }],
    } as never);
    player.findComponent(PlayerControls).vm.$emit("select-audio-track", { ...audio[1], codec: "dts" });
    await flushPromises();
    expect(media.getPlaybackInfo).toHaveBeenLastCalledWith(
        1,
        {},
        expect.objectContaining({ audioStreamIndex: 2, enableDirectPlay: false }),
    );
    expect(media.startAudioTranscode).toHaveBeenCalledWith(1, expect.objectContaining({ audioStreamIndex: 2 }));
    expect(media.startTranscode).not.toHaveBeenCalled();
});

it("negotiates HLS for a non-default initial audio track when native track selection is unavailable", async () => {
    vi.spyOn(
        HTMLMediaElement.prototype as HTMLMediaElement & { audioTracks: unknown },
        "audioTracks",
        "get",
    ).mockReturnValue(undefined);
    await openPlayer({}, 2);
    expect(media.getPlaybackInfo).toHaveBeenCalledWith(
        1,
        {},
        expect.objectContaining({
            enableDirectPlay: false,
            audioStreamIndex: 2,
        }),
    );
});

it("does not re-add an external subtitle that was disabled during download", async () => {
    const player = await openPlayer({ user_view: { watched: false, duration_seconds: 3600, position_seconds: 600 } });
    let resolveSubtitle!: (value: unknown) => void;
    vi.mocked(fetch).mockReturnValueOnce(
        new Promise((resolve) => {
            resolveSubtitle = resolve;
        }) as never,
    );
    const controls = player.findComponent(PlayerControls);
    controls.vm.$emit("select-subtitle-track", { ...imageSubtitle, codec: "subrip" });
    await flushPromises();
    controls.vm.$emit("select-subtitle-track", null);
    resolveSubtitle({ ok: true, text: async () => "WEBVTT\n" });
    await flushPromises();
    expect(player.findAll("track")).toHaveLength(0);
    expect(URL.createObjectURL).not.toHaveBeenCalled();
});

it("stops a failed HLS startup without attaching its playlist", async () => {
    vi.mocked(media.getHlsStatus).mockResolvedValue({
        id: "job-1",
        status: "failed",
        error_message: "encoder failed",
    } as never);
    await openPlayer();
    expect(media.stopHls).toHaveBeenCalledTimes(1);
    expect(media.stopHls).toHaveBeenCalledWith("job-1");
    expect(hlsPlayers).toHaveLength(0);
    expect(media.getDirectStreamUrl).not.toHaveBeenCalled();
});

it("coalesces 20 seeks during a slow job startup into only two replacement jobs", async () => {
    const player = await openPlayer();
    let resolveJob!: (value: never) => void;
    vi.mocked(media.startRemux).mockReturnValueOnce(
        new Promise((resolve) => {
            resolveJob = resolve;
        }),
    );
    const controls = player.findComponent(PlayerControls);
    controls.vm.$emit("seek", 30);
    await flushPromises();
    for (let index = 2; index <= 20; index++) {
        controls.vm.$emit("seek", index * 30);
        await flushPromises();
    }
    expect(media.startRemux).toHaveBeenCalledTimes(2); // Original + one startup still in flight.
    resolveJob({ id: "superseded-seek", status: "running", start_time: 30 } as never);
    await flushPromises();
    expect(media.startRemux).toHaveBeenCalledTimes(3); // Only the final requested seek starts next.
    expect(media.startRemux).toHaveBeenLastCalledWith(1, expect.objectContaining({ startTime: 600 }));
    expect(media.stopHls).toHaveBeenCalledWith("superseded-seek");
    expect(controls.props("displayCurrentTime")).toBe(600);
});

it("toggles playback on video clicks, but lets an open menu dismiss first", async () => {
    vi.useFakeTimers();
    const player = await openPlayer({}, undefined, false, undefined, undefined, true);
    const video = player.get("video");
    await video.trigger("play");
    vi.mocked(HTMLMediaElement.prototype.pause).mockClear();
    await player.get('button[aria-label^="player.audio_tracks"]').trigger("click");
    await video.trigger("click");
    await vi.advanceTimersByTimeAsync(350);
    expect(player.find("fieldset").exists()).toBe(false);
    expect(HTMLMediaElement.prototype.pause).not.toHaveBeenCalled();
    await player.trigger("mouseleave");
    expect(player.getComponent(PlayerControls).props("visible")).toBe(false);
    await video.trigger("click");
    await vi.advanceTimersByTimeAsync(350);
    expect(HTMLMediaElement.prototype.pause).toHaveBeenCalledOnce();
    await video.trigger("pause");
    vi.mocked(HTMLMediaElement.prototype.play).mockClear();
    await video.trigger("click");
    await vi.advanceTimersByTimeAsync(350);
    expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce();
});

it("toggles fullscreen on video double-clicks without changing playback", async () => {
    vi.useFakeTimers();
    const player = await openPlayer();
    const video = player.get("video");
    const container = player.get<HTMLElement>(".custom-video-player").element;
    container.requestFullscreen = vi.fn().mockResolvedValue(undefined);
    await video.trigger("play");
    vi.mocked(HTMLMediaElement.prototype.play).mockClear();
    vi.mocked(HTMLMediaElement.prototype.pause).mockClear();
    const doubleClick = async () => {
        await video.trigger("click", { detail: 1 });
        await vi.advanceTimersByTimeAsync(120);
        await video.trigger("click", { detail: 2 });
        await video.trigger("dblclick");
        await vi.advanceTimersByTimeAsync(500);
    };
    await doubleClick();
    expect(container.requestFullscreen).toHaveBeenCalledOnce();
    Object.defineProperty(document, "fullscreenElement", { configurable: true, value: container });
    Object.defineProperty(document, "exitFullscreen", { configurable: true, value: vi.fn() });
    try {
        await video.trigger("pause");
        await doubleClick();
        expect(document.exitFullscreen).toHaveBeenCalledOnce();
        expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
        expect(HTMLMediaElement.prototype.pause).not.toHaveBeenCalled();
    } finally {
        Reflect.deleteProperty(document, "fullscreenElement");
        Reflect.deleteProperty(document, "exitFullscreen");
    }
});

it("keeps controls visible while a track or quality menu is open", async () => {
    vi.useFakeTimers();
    const player = await openPlayer();
    await player.find("video").trigger("play");
    const controls = player.findComponent(PlayerControls);
    controls.vm.$emit("toggle-resolution-menu");
    await vi.advanceTimersByTimeAsync(3000);
    expect(controls.props("visible")).toBe(true);
    expect(controls.props("showResolutionMenu")).toBe(true);
});

it("renegotiates pending audio selection when a seek supersedes the audio request", async () => {
    const player = await openPlayer();
    const source = { ...remuxSource, PlayMethod: "Transcode", TranscodingType: "audio-only", IsRemuxOnly: false };
    let resolveInfo!: (value: never) => void;
    vi.mocked(media.getPlaybackInfo)
        .mockReturnValueOnce(
            new Promise((resolve) => {
                resolveInfo = resolve;
            }),
        )
        .mockResolvedValue({ MediaSources: [source] } as never);
    vi.mocked(media.getHlsStatus).mockResolvedValue({
        id: "job-1",
        status: "running",
        start_time: 0,
        transcoded_duration: 120,
    } as never);
    const controls = player.findComponent(PlayerControls);
    controls.vm.$emit("select-audio-track", { ...audio[1], codec: "dts" });
    await flushPromises();
    controls.vm.$emit("seek", 30);
    resolveInfo({ MediaSources: [source] } as never);
    await flushPromises();
    expect(media.getPlaybackInfo).toHaveBeenCalledTimes(3);
    expect(media.getPlaybackInfo).toHaveBeenLastCalledWith(1, {}, expect.objectContaining({ audioStreamIndex: 2 }));
    expect(media.startAudioTranscode).toHaveBeenCalledWith(
        1,
        expect.objectContaining({ audioStreamIndex: 2, startTime: 30 }),
    );
});

it("groups fullscreen and close in the heading and leaves info at the end of the bar", async () => {
    const player = await openPlayer({}, undefined, false, undefined, undefined, true);
    const controls = player.getComponent(PlayerControls);
    const fullscreen = controls.get('button[aria-label="player.fullscreen"]');
    expect(fullscreen.element.nextElementSibling?.getAttribute("aria-label")).toBe("player.close");
    expect(controls.find(".control-bar [aria-label='player.fullscreen']").exists()).toBe(false);
    expect(controls.get(".control-bar > button:last-child").attributes("aria-label")).toBe("player.toggle_info_panel");
    const container = player.get<HTMLElement>(".custom-video-player").element;
    container.requestFullscreen = vi.fn().mockResolvedValue(undefined);
    await fullscreen.trigger("click");
    expect(controls.emitted("toggle-fullscreen")).toHaveLength(1);
});

it("keeps original quality without forcing the first smaller preset when source dimensions are missing", async () => {
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ ...remuxSource, AvailableResolutions: [smaller] }],
    } as never);
    const player = await openPlayer();
    const controls = player.getComponent(PlayerControls);
    expect(controls.props("selectedResolution")).toBeNull();
    expect(controls.props("selectedResolutionLabel")).toBe("Original");
});

it("identifies the original resolution in both the control and the quality menu", async () => {
    const player = await openPlayer({}, undefined, false, undefined, undefined, true);
    const controls = player.getComponent(PlayerControls);
    const trigger = controls.get('button[aria-label^="player.quality"]');
    expect(trigger.text()).toBe("Original (1920x1080)");
    await trigger.trigger("click");
    expect(controls.get("fieldset button").text()).toBe(trigger.text());
});

it("preserves a pending quality selection when seeking before negotiation completes", async () => {
    const player = await openPlayer();
    const source = {
        ...remuxSource,
        PlayMethod: "Transcode",
        TranscodingType: "full",
        IsRemuxOnly: false,
        TranscodeSettings: { VideoCodec: "h264", MaxWidth: 1280, MaxHeight: 720 },
    };
    let resolveInfo!: (value: never) => void;
    vi.mocked(media.getPlaybackInfo)
        .mockReturnValueOnce(
            new Promise((resolve) => {
                resolveInfo = resolve;
            }),
        )
        .mockResolvedValue({ MediaSources: [source] } as never);
    const controls = player.findComponent(PlayerControls);
    controls.vm.$emit("select-resolution", smaller);
    await flushPromises();
    controls.vm.$emit("seek", 300);
    resolveInfo({ MediaSources: [source] } as never);
    await flushPromises();
    expect(media.getPlaybackInfo).toHaveBeenLastCalledWith(
        1,
        {},
        expect.objectContaining({ requestedResolution: expect.objectContaining({ width: 1280, height: 720 }) }),
    );
    expect(media.startTranscode).toHaveBeenCalledWith(
        1,
        expect.objectContaining({ maxWidth: 1280, maxHeight: 720, startTime: 300 }),
    );
    expect(controls.props("selectedResolutionLabel")).toBe("720p");
});

it("encodes video when burning subtitles into a copy-only remux plan", async () => {
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ ...remuxSource, TranscodeSettings: { VideoCodec: "copy", AudioCodec: "copy" } }],
    } as never);
    const player = await openPlayer();
    player.findComponent(PlayerControls).vm.$emit("select-subtitle-track", imageSubtitle);
    await flushPromises();
    expect(media.startTranscode).toHaveBeenCalledWith(
        1,
        expect.objectContaining({ videoCodec: "h264", subtitleStreamIndex: 4 }),
    );
});

it("allows closing the player from a fatal error overlay", async () => {
    vi.mocked(media.getHlsStatus).mockResolvedValue({ status: "failed", error_message: "encoder failed" } as never);
    const player = await openPlayer({}, undefined, true);
    const closeButton = player
        .findComponent(PlayerStatusOverlays)
        .findAll("button")
        .find((button) => button.text() === "player.close");
    expect(closeButton).toBeDefined();
    await closeButton?.trigger("click");
    expect(player.emitted("close")).toHaveLength(1);
});

it("disables copying a source the decoder rejected while retaining the HLS fallback", async () => {
    vi.mocked(buildPlaybackProfile).mockResolvedValueOnce({ profile: {} as never, allowVideoStreamCopy: false });
    await openPlayer();
    expect(media.getPlaybackInfo).toHaveBeenCalledWith(
        1,
        expect.anything(),
        expect.objectContaining({ allowVideoStreamCopy: false }),
    );
});

it("propagates the selected video and monotone generation through negotiation, start and heartbeat", async () => {
    const player = await openPlayer(
        { video_tracks: [{ stream_index: 0, is_default: true }, { stream_index: 5 }] },
        undefined,
        false,
        5,
    );
    expect(buildPlaybackProfile).toHaveBeenCalledWith(expect.objectContaining({ stream_index: 5 }), undefined);
    expect(playbackSessions.create).toHaveBeenCalledWith(
        expect.objectContaining({ videoStreamIndex: 5 }),
        expect.any(AbortSignal),
    );
    expect(media.getPlaybackInfo).toHaveBeenLastCalledWith(
        1,
        expect.anything(),
        expect.objectContaining({ videoStreamIndex: 5, enableDirectPlay: false, playbackGeneration: 1 }),
    );
    expect(media.startRemux).toHaveBeenLastCalledWith(
        1,
        expect.objectContaining({ videoStreamIndex: 5, playbackGeneration: 1, sessionId: "session" }),
    );
    expect(playbackSessions.heartbeat).toHaveBeenLastCalledWith(
        "session",
        expect.objectContaining({ videoStreamIndex: 5, playbackGeneration: 1 }),
    );
    player.findComponent(PlayerControls).vm.$emit("select-audio-track", audio[1]);
    await flushPromises();
    expect(media.startRemux).toHaveBeenLastCalledWith(
        1,
        expect.objectContaining({ videoStreamIndex: 5, playbackGeneration: 2 }),
    );
    expect(playbackSessions.heartbeat).toHaveBeenLastCalledWith(
        "session",
        expect.objectContaining({ playbackGeneration: 2 }),
    );
});

it("closes the session and suppresses retries after an unknown start outcome", async () => {
    vi.mocked(media.startRemux).mockRejectedValue(new TypeError("Network lost after send"));
    const player = await openPlayer({}, undefined, true);
    expect(playbackSessions.end).toHaveBeenCalledWith("session", expect.any(AbortSignal));
    expect(media.startRemux).toHaveBeenCalledOnce();
    expect(player.findComponent(PlayerStatusOverlays).props("canRetry")).toBe(false);
    expect(player.findComponent(PlayerStatusOverlays).props("errorMessage")).toBe("player.sessionUnknown");
});

it("honors Pause clicked while a quality replacement is still starting", async () => {
    const player = await openPlayer();
    await player.find("video").trigger("play");
    let complete: (job: never) => void = () => {};
    vi.mocked(media.startTranscode).mockReturnValueOnce(
        new Promise((resolve) => {
            complete = resolve;
        }),
    );
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ ...remuxSource, IsRemuxOnly: false, TranscodingType: "full", PlayMethod: "Transcode" }],
    } as never);
    const controls = player.findComponent(PlayerControls);
    controls.vm.$emit("select-resolution", smaller);
    await flushPromises();
    expect(controls.props("isPlaying")).toBe(true);
    controls.vm.$emit("toggle-play");
    await flushPromises();
    expect(controls.props("isPlaying")).toBe(false);
    const job = { id: "replacement", status: "running", start_time: 0 };
    jobs.set(job.id, job);
    vi.mocked(HTMLMediaElement.prototype.play).mockClear();
    complete(job as never);
    await flushPromises();
    hlsPlayers.at(-1)?.listeners.get("buffer")?.();
    await flushPromises();
    expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
    expect(controls.props("isPlaying")).toBe(false);
});

it.each(["hls", "direct"])("offers Play after %s autoplay is denied and retries on user action", async (method) => {
    if (method === "direct")
        vi.mocked(media.getPlaybackInfo).mockResolvedValue({
            MediaSources: [{ PlayMethod: "DirectPlay", DirectStreamUrl: "/direct" }],
        } as never);
    const denied = new DOMException("User gesture required", "NotAllowedError");
    const warning = vi.spyOn(console, "warn").mockImplementationOnce(() => {});
    vi.mocked(HTMLMediaElement.prototype.play).mockRejectedValueOnce(denied);
    const player = await openPlayer();
    if (method === "hls") hlsPlayers.at(-1)?.listeners.get("buffer")?.();
    else await player.find("video").trigger("canplay");
    await flushPromises();
    expect(warning).toHaveBeenCalledWith("Autoplay blocked:", denied);
    const controls = player.findComponent(PlayerControls);
    expect(controls.props("isPlaying")).toBe(false);
    controls.vm.$emit("toggle-play");
    await flushPromises();
    expect(HTMLMediaElement.prototype.play).toHaveBeenCalledTimes(2);
    expect(controls.props("isPlaying")).toBe(true);
});

it.each([
    ["hls", "AbortError"],
    ["direct", "AbortError"],
    ["hls", "NotAllowedError"],
    ["direct", "NotAllowedError"],
])("ignores an old %s play rejection (%s) after a replacement starts", async (method, errorName) => {
    if (method === "direct")
        vi.mocked(media.getPlaybackInfo).mockResolvedValue({
            MediaSources: [{ PlayMethod: "DirectPlay", DirectStreamUrl: "/direct" }],
        } as never);
    let rejectOldPlay: (reason: Error) => void = () => {};
    vi.mocked(HTMLMediaElement.prototype.play).mockReturnValueOnce(
        new Promise((_resolve, reject) => {
            rejectOldPlay = reject;
        }),
    );
    const player = await openPlayer();
    if (method === "hls") hlsPlayers.at(-1)?.listeners.get("buffer")?.();
    else await player.find("video").trigger("canplay");
    await flushPromises();
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({ MediaSources: [remuxSource] } as never);
    const controls = player.findComponent(PlayerControls);
    controls.vm.$emit("select-audio-track", audio[1]);
    await flushPromises();
    hlsPlayers.at(-1)?.listeners.get("buffer")?.();
    await flushPromises();
    rejectOldPlay(new DOMException("Previous source was replaced", errorName));
    await flushPromises();
    expect(controls.props("isPlaying")).toBe(true);
    expect(HTMLMediaElement.prototype.play).toHaveBeenCalledTimes(2);
});

it("resolves automatic track preferences once before creating the first stream", async () => {
    const subtitle = { id: 5, stream_index: 5, codec: "subrip", language: "fra", is_default: false, is_forced: true };
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [
            { ...remuxSource, AudioStreamIndex: 2, SubtitleStreamIndex: 5, SubtitleDeliveryMethod: "External" },
        ],
    } as never);
    const player = await openPlayer({ subtitle_tracks: [subtitle] });
    expect(media.getPlaybackInfo).toHaveBeenCalledOnce();
    expect(media.getPlaybackInfo).toHaveBeenCalledWith(
        1,
        expect.anything(),
        expect.objectContaining({ audioStreamIndex: undefined, subtitleStreamIndex: undefined }),
    );
    expect(media.startRemux).toHaveBeenCalledExactlyOnceWith(1, expect.objectContaining({ audioStreamIndex: 2 }));
    const controls = player.findComponent(PlayerControls);
    expect(controls.props("selectedAudioTrack").stream_index).toBe(2);
    expect(controls.props("selectedSubtitleTrack").stream_index).toBe(5);
    expect(player.find("track[data-external]").exists()).toBe(true);
    controls.vm.$emit("select-subtitle-track", null);
    await flushPromises();
    expect(media.startRemux).toHaveBeenCalledOnce();
    controls.vm.$emit("select-resolution", smaller);
    await flushPromises();
    expect(media.getPlaybackInfo).toHaveBeenLastCalledWith(
        1,
        expect.anything(),
        expect.objectContaining({ audioStreamIndex: 2, subtitleStreamIndex: -1 }),
    );
    expect(controls.props("selectedSubtitleTrack")).toBeNull();
    controls.vm.$emit("seek", 800);
    await flushPromises();
    expect(controls.props("selectedSubtitleTrack")).toBeNull();
    expect(media.startRemux).toHaveBeenCalledTimes(3);
});

it("passes explicit audio and subtitles-off before resolving preferences", async () => {
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ ...remuxSource, AudioStreamIndex: 3, SubtitleStreamIndex: null }],
    } as never);
    const player = await openPlayer({}, 3, false, undefined, -1);
    expect(media.getPlaybackInfo).toHaveBeenCalledWith(
        1,
        expect.anything(),
        expect.objectContaining({ audioStreamIndex: 3, subtitleStreamIndex: -1 }),
    );
    expect(player.findComponent(PlayerControls).props("selectedAudioTrack").stream_index).toBe(3);
    expect(player.findComponent(PlayerControls).props("selectedSubtitleTrack")).toBeNull();
});

it("renegotiates a preferred image-subtitle plan when the user turns subtitles off", async () => {
    vi.mocked(media.getPlaybackInfo).mockResolvedValueOnce({
        MediaSources: [
            {
                ...remuxSource,
                PlayMethod: "Transcode",
                IsRemuxOnly: false,
                TranscodingType: "full",
                AudioStreamIndex: 1,
                SubtitleStreamIndex: 4,
                SubtitleDeliveryMethod: "Encode",
                TranscodeSettings: { VideoCodec: "h264" },
            },
        ],
    } as never);
    const player = await openPlayer();
    expect(media.startTranscode).toHaveBeenCalledWith(1, expect.objectContaining({ subtitleStreamIndex: 4 }));
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ ...remuxSource, AudioStreamIndex: 1, SubtitleStreamIndex: null }],
    } as never);
    player.findComponent(PlayerControls).vm.$emit("select-subtitle-track", null);
    await flushPromises();
    expect(media.getPlaybackInfo).toHaveBeenLastCalledWith(
        1,
        expect.anything(),
        expect.objectContaining({ subtitleStreamIndex: -1 }),
    );
    expect(media.startRemux).toHaveBeenCalledOnce();
    expect(media.stopHls).toHaveBeenCalledWith("job-1");
});

it("keeps an explicit Off chosen while the first preference negotiation is pending", async () => {
    let complete: (response: never) => void = () => {};
    vi.mocked(media.getPlaybackInfo).mockReturnValueOnce(
        new Promise((resolve) => {
            complete = resolve;
        }),
    );
    const player = await openPlayer();
    player.findComponent(PlayerControls).vm.$emit("select-subtitle-track", null);
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ ...remuxSource, AudioStreamIndex: 1, SubtitleStreamIndex: null }],
    } as never);
    complete({ MediaSources: [{ ...remuxSource, AudioStreamIndex: 1, SubtitleStreamIndex: 4 }] } as never);
    await flushPromises();
    expect(media.getPlaybackInfo).toHaveBeenLastCalledWith(
        1,
        expect.anything(),
        expect.objectContaining({ subtitleStreamIndex: -1 }),
    );
    expect(player.findComponent(PlayerControls).props("selectedSubtitleTrack")).toBeNull();
    expect(media.startTranscode).not.toHaveBeenCalled();
    expect(media.startRemux).toHaveBeenCalledOnce();
});

it("does not emit ended when progress crosses the watched threshold", async () => {
    const player = await openPlayer();
    const video = player.get("video");
    video.element.currentTime = 3500;
    await video.trigger("timeupdate");
    await video.trigger("ended");
    await flushPromises();
    expect(player.emitted("ended")).toBeUndefined();
});
it("persists the final position before emitting a real ended event once", async () => {
    const player = await openPlayer();
    const video = player.get("video");
    Object.defineProperty(video.element, "ended", { configurable: true, value: true });
    video.element.currentTime = 3600;
    await video.trigger("ended");
    await flushPromises();
    expect(playbackSessions.heartbeat).toHaveBeenLastCalledWith(
        "session",
        expect.objectContaining({ positionSeconds: 3600, isPaused: true }),
    );
    expect(player.emitted("ended")).toHaveLength(1);
    await video.trigger("ended");
    await flushPromises();
    expect(player.emitted("ended")).toHaveLength(1);
});
it("does not emit a stale ended after closing during the final heartbeat", async () => {
    const player = await openPlayer();
    let finish: (value: never) => void = () => {};
    vi.mocked(playbackSessions.heartbeat).mockReturnValue(
        new Promise((resolve) => {
            finish = resolve;
        }),
    );
    const video = player.get("video");
    Object.defineProperty(video.element, "ended", { configurable: true, value: true });
    await video.trigger("ended");
    player.unmount();
    wrapper = undefined;
    finish({ kicked: false } as never);
    await flushPromises();
    expect(player.emitted("ended")).toBeUndefined();
});
it("does not resurrect continuation after an action during the final heartbeat", async () => {
    const player = await openPlayer();
    let finish: (value: never) => void = () => {};
    vi.mocked(playbackSessions.heartbeat).mockReturnValue(
        new Promise((resolve) => {
            finish = resolve;
        }),
    );
    const video = player.get("video");
    Object.defineProperty(video.element, "ended", { configurable: true, value: true });
    await video.trigger("ended");
    // The new selection is still negotiating; the DOM source has not changed yet.
    vi.mocked(media.getPlaybackInfo).mockReturnValue(new Promise(() => {}));
    player.getComponent(PlayerControls).vm.$emit("select-resolution", smaller);
    finish({ kicked: false } as never);
    await flushPromises();
    expect(player.emitted("ended")).toBeUndefined();
});
it("resumes an active rewatch independently of the watched badge", async () => {
    await openPlayer({
        user_view: { watched: true, resume_active: true, duration_seconds: 3600, position_seconds: 1200 },
    });
    expect(media.startRemux).toHaveBeenCalledWith(1, expect.objectContaining({ startTime: 1200 }));
});

it("revokes the session with keepalive on pagehide and stops heartbeat and HLS without Vue unmount", async () => {
    vi.useFakeTimers();
    const player = await openPlayer();
    const video = player.get("video");
    video.element.currentTime = 120;
    await video.trigger("timeupdate");
    const heartbeats = vi.mocked(playbackSessions.heartbeat).mock.calls.length;
    window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: false }));
    await flushPromises();
    expect(playbackSessions.endKeepalive).toHaveBeenCalledExactlyOnceWith("session");
    expect(hlsPlayers.every((instance) => instance.destroyed)).toBe(true);
    expect(player.emitted("activity")).toBeDefined();
    await vi.advanceTimersByTimeAsync(30000);
    expect(playbackSessions.heartbeat).toHaveBeenCalledTimes(heartbeats);
    player.unmount();
    wrapper = undefined;
    expect(playbackSessions.end).not.toHaveBeenCalled();
    expect(playbackSessions.endKeepalive).toHaveBeenCalledTimes(1);
});
it("does not finish a pending stream negotiation after pagehide", async () => {
    let finish: (value: never) => void = () => {};
    vi.mocked(media.getPlaybackInfo).mockReturnValue(
        new Promise((resolve) => {
            finish = resolve;
        }),
    );
    await openPlayer();
    window.dispatchEvent(new PageTransitionEvent("pagehide"));
    finish({ MediaSources: [remuxSource] } as never);
    await flushPromises();
    expect(playbackSessions.endKeepalive).toHaveBeenCalledWith("session");
    expect(media.startRemux).not.toHaveBeenCalled();
    expect(media.startTranscode).not.toHaveBeenCalled();
});
it("restores a bfcache page with a fresh-instance snapshot preserving position and paused intent", async () => {
    const player = await openPlayer();
    const video = player.get("video");
    video.element.currentTime = 123;
    video.element.volume = 0.42;
    video.element.muted = true;
    await video.trigger("volumechange");
    await video.trigger("timeupdate");
    player.getComponent(PlayerControls).vm.$emit("toggle-play");
    window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
    expect(playbackSessions.endKeepalive).toHaveBeenCalledExactlyOnceWith("session");
    window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: false }));
    expect(player.emitted("restore")).toBeUndefined();
    window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
    expect(player.emitted("restore")).toEqual([
        [
            expect.objectContaining({
                positionSeconds: 123,
                playing: false,
                volume: 0.42,
                muted: true,
                audioStreamIndex: 1,
                subtitleStreamIndex: -1,
                resolution: original,
            }),
        ],
    ]);
    window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
    expect(player.emitted("restore")).toHaveLength(1);
});
it("keeps restored quality and explicit subtitles off while creating a fresh paused session", async () => {
    wrapper = mount(CustomVideoPlayer, {
        props: {
            mediaFile: { id: 1, duration: 3600, audio_tracks: audio, subtitle_tracks: [imageSubtitle] } as never,
            restoreState: {
                positionSeconds: 123,
                playing: false,
                volume: 0.37,
                muted: true,
                audioStreamIndex: 2,
                subtitleStreamIndex: -1,
                resolution: smaller,
            },
        },
        global: { stubs: { PlayerControls: true, PlayerInfoPanel: true, PlayerStatusOverlays: true } },
    });
    await flushPromises();
    expect(playbackSessions.create).toHaveBeenCalledOnce();
    expect(media.getPlaybackInfo).toHaveBeenCalledWith(
        1,
        expect.anything(),
        expect.objectContaining({
            audioStreamIndex: 2,
            subtitleStreamIndex: -1,
            requestedResolution: { width: 1280, height: 720 },
        }),
    );
    expect(media.startRemux).toHaveBeenCalledWith(1, expect.objectContaining({ startTime: 123 }));
    expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
    expect(wrapper.get("video").element.volume).toBe(0.37);
    expect(wrapper.get("video").element.muted).toBe(true);
    expect(wrapper.getComponent(PlayerControls).props("isPlaying")).toBe(false);
});

it("renegotiates a capped transcode after exhausted remux decoder recovery", async () => {
    await openPlayer();
    const hls = hlsPlayers[0];
    vi.mocked(media.getPlaybackInfo).mockResolvedValueOnce({
        MediaSources: [
            {
                PlayMethod: "Transcode",
                TranscodingType: "full",
                TranscodingUrl: "/start",
                TranscodeSettings: { MaxWidth: 1280 },
            },
        ],
    } as never);
    for (let i = 0; i < 4; i++) hls.listeners.get("error")?.(null, { fatal: true, type: "media" });
    await flushPromises();
    expect(hls.recoverMediaError).toHaveBeenCalledTimes(3);
    expect(media.getPlaybackInfo).toHaveBeenLastCalledWith(
        1,
        expect.anything(),
        expect.objectContaining({ allowVideoStreamCopy: false, playbackGeneration: 2 }),
    );
    expect(media.startTranscode).toHaveBeenCalledWith(1, expect.objectContaining({ maxWidth: 1280 }));
    expect(hls.destroyed).toBe(true);
});

it("falls back once after a native decode error and preserves the position", async () => {
    vi.mocked(media.getPlaybackInfo)
        .mockResolvedValueOnce({ MediaSources: [{ PlayMethod: "DirectPlay", DirectStreamUrl: "/direct" }] } as never)
        .mockResolvedValueOnce({
            MediaSources: [{ PlayMethod: "Transcode", TranscodingType: "full", TranscodingUrl: "/start" }],
        } as never);
    const player = await openPlayer();
    const video = player.get("video");
    video.element.currentTime = 47;
    await video.trigger("timeupdate");
    Object.defineProperty(video.element, "error", { value: { code: 3, MEDIA_ERR_DECODE: 3 } });
    await video.trigger("error");
    await flushPromises();
    expect(media.startTranscode).toHaveBeenCalledWith(1, expect.objectContaining({ startTime: 47 }));
    expect(media.startTranscode).toHaveBeenCalledOnce();
});

describe("local picture settings", () => {
    const hdr = { video_tracks: [{ stream_index: 0, color_transfer: "smpte2084" }] };
    const slider = 'input[aria-describedby$="-profile"]';
    const keys = ["sdr", "hdrOnSdr", "hdrOnHdr"].map((name) => `ferelix.player.gamma.${name}`);
    beforeEach(() => {
        const storage = new Map<string, string>();
        vi.spyOn(localStorage, "getItem").mockImplementation((key) => storage.get(key) ?? null);
        vi.spyOn(localStorage, "setItem").mockImplementation((key, value) => {
            storage.set(key, value);
        });
        vi.spyOn(localStorage, "removeItem").mockImplementation((key) => {
            storage.delete(key);
        });
    });

    it("previews gamma on the video only and resets to unfiltered playback without restarting the stream", async () => {
        const player = await openPlayer(hdr, undefined, false, undefined, undefined, true);
        const video = player.get("video").element;
        const button = player.findAll("button").find((b) => b.text().includes("player.picture.title"));
        if (!button) throw new Error("Missing picture button");
        expect(video.style.filter).toBe("");
        expect(player.find("filter").exists()).toBe(false);
        await button.trigger("click");
        expect(player.text()).toContain("player.picture.hdrOnSdr");
        expect(player.text()).toMatch(/player.picture.darker.*player.picture.lighter/);
        await player.get(slider).setValue("0.72");
        expect(player.get("feFuncR").attributes("exponent")).toBe("1.28");
        await player.get(slider).setValue("1.28");
        const filter = player.get("filter");
        expect(video.style.filter).toContain(`#${filter.attributes("id")}`);
        expect(filter.findAll("feComponentTransfer > *").map((c) => c.attributes("exponent"))).toEqual([
            "0.72",
            "0.72",
            "0.72",
        ]);
        expect(localStorage.getItem(keys[1])).toBe("0.72");
        await player.get("fieldset button").trigger("click");
        expect(video.style.filter).toBe("");
        expect(player.find("filter").exists()).toBe(false);
        expect(localStorage.getItem(keys[1])).toBeNull();
        await player.get(slider).trigger("keydown", { key: "Escape" });
        expect(player.find(slider).exists()).toBe(false);
        expect(media.getPlaybackInfo).toHaveBeenCalledTimes(1);
        expect(media.startRemux).toHaveBeenCalledTimes(1);
    });

    it("switches independent preferences on display changes and when the server tone maps", async () => {
        let change: ((event: { matches: boolean }) => void) | undefined;
        const remove = vi.fn();
        vi.spyOn(window, "matchMedia").mockReturnValue({
            matches: false,
            addEventListener: (_type: string, handler: typeof change) => {
                change = handler;
            },
            removeEventListener: remove,
        } as unknown as MediaQueryList);
        localStorage.setItem(keys[0], "1.2");
        localStorage.setItem(keys[1], "0.8");
        localStorage.setItem(keys[2], "0.95");
        vi.mocked(media.getPlaybackInfo).mockResolvedValueOnce({
            MediaSources: [
                { ...remuxSource, PlayMethod: "Transcode", TranscodingType: "audio-only", IsRemuxOnly: false },
            ],
        } as never);
        const player = await openPlayer(hdr);
        const controls = player.getComponent(PlayerControls);
        expect(controls.props()).toMatchObject({ gamma: 0.8, gammaProfile: "hdrOnSdr" });
        change?.({ matches: true });
        await flushPromises();
        expect(controls.props()).toMatchObject({ gamma: 0.95, gammaProfile: "hdrOnHdr" });
        controls.vm.$emit("set-gamma", 1.14);
        change?.({ matches: false });
        await flushPromises();
        expect(controls.props("gamma")).toBe(0.8);
        controls.vm.$emit("select-subtitle-track", imageSubtitle);
        await flushPromises();
        expect(controls.props()).toMatchObject({ gamma: 1.2, gammaProfile: "sdr" });
        controls.vm.$emit("set-gamma", 1);
        expect(keys.map((key) => localStorage.getItem(key))).toEqual([null, "0.8", "1.14"]);
        player.unmount();
        wrapper = undefined;
        expect(remove).toHaveBeenCalledWith("change", change);
    });

    it("uses the selected track, ignores invalid values and remembers HLG gamma after remount", async () => {
        const file = {
            video_tracks: [
                { stream_index: 0, is_default: true, color_transfer: "bt709" },
                { stream_index: 2, color_transfer: "arib-std-b67" },
            ],
        };
        localStorage.setItem(keys[1], "1.8");
        const player = await openPlayer(file, undefined, false, 2);
        const controls = player.getComponent(PlayerControls);
        expect(controls.props()).toMatchObject({ gamma: 1, gammaProfile: "hdrOnSdr" });
        controls.vm.$emit("set-gamma", Number.NaN);
        expect(localStorage.getItem(keys[1])).toBe("1.8");
        controls.vm.$emit("set-gamma", 0.76);
        player.unmount();
        wrapper = undefined;
        await flushPromises();
        const next = await openPlayer(file, undefined, false, 2);
        expect(next.getComponent(PlayerControls).props("gamma")).toBe(0.76);
    });

    it("keeps image controls open during playback and closes other menus", async () => {
        vi.useFakeTimers();
        const player = await openPlayer();
        const controls = player.getComponent(PlayerControls);
        await player.get("video").trigger("play");
        controls.vm.$emit("toggle-audio-menu");
        controls.vm.$emit("toggle-image-menu");
        await vi.advanceTimersByTimeAsync(3100);
        expect(controls.props()).toMatchObject({
            visible: true,
            showImageMenu: true,
            showAudioMenu: false,
            gammaProfile: "sdr",
        });
        controls.vm.$emit("toggle-resolution-menu");
        await player.vm.$nextTick();
        expect(controls.props()).toMatchObject({ showImageMenu: false, showResolutionMenu: true });
    });
});

it("reports stalls, recovery and pauses without dropping a transition during a heartbeat", async () => {
    const player = await openPlayer();
    const video = player.get("video");
    await video.trigger("play");
    await flushPromises();
    const delayed = Promise.withResolvers<{ kicked: boolean }>();
    vi.mocked(playbackSessions.heartbeat).mockReturnValueOnce(delayed.promise as never);
    await video.trigger("waiting");
    expect(playbackSessions.heartbeat).toHaveBeenLastCalledWith(
        "session",
        expect.objectContaining({ isPaused: false, isBuffering: true }),
    );
    await video.trigger("playing");
    delayed.resolve({ kicked: false });
    await flushPromises();
    expect(playbackSessions.heartbeat).toHaveBeenLastCalledWith(
        "session",
        expect.objectContaining({ isPaused: false, isBuffering: false }),
    );
    await video.trigger("waiting");
    await video.trigger("pause");
    await flushPromises();
    expect(playbackSessions.heartbeat).toHaveBeenLastCalledWith(
        "session",
        expect.objectContaining({ isPaused: true, isBuffering: false }),
    );
});

it("uses Enter to skip, undo, or toggle playback without repeating a held key", async () => {
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ PlayMethod: "DirectPlay", DirectStreamUrl: "/direct" }],
        MediaSegments: [{ kind: "intro", start_ms: 10000, end_ms: 40000, automatic: false }],
        SkipPreferences: { intro: "ask", credits: "ask" },
    } as never);
    const player = await openPlayer();
    const video = player.get("video");
    Object.defineProperty(video.element, "duration", { value: 3600 });
    await video.trigger("loadedmetadata");
    await video.trigger("canplay");
    await video.trigger("play");
    const enter = async (repeat = false) => {
        window.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", repeat }));
        await flushPromises();
    };
    vi.mocked(video.element.pause).mockClear();
    await enter();
    expect(video.element.pause).toHaveBeenCalledOnce();
    vi.mocked(video.element.play).mockClear();
    await enter();
    expect(video.element.play).toHaveBeenCalledOnce();
    video.element.currentTime = 12;
    await video.trigger("timeupdate");
    const controls = player.getComponent(PlayerControls);
    controls.vm.$emit("toggle-audio-menu");
    await enter();
    expect(video.element.currentTime).toBe(12);
    controls.vm.$emit("toggle-audio-menu");
    await flushPromises();
    await enter();
    expect(video.element.currentTime).toBe(40);
    await enter(true);
    expect(video.element.currentTime).toBe(40);
    await enter();
    expect(video.element.currentTime).toBe(12);
    expect(video.element.pause).toHaveBeenCalledOnce();
});

it("reveals controls and briefly shows the latest transport action", async () => {
    vi.useFakeTimers();
    const player = await openPlayer();
    const video = player.get("video");
    const controls = player.getComponent(PlayerControls);
    await video.trigger("play");
    await vi.advanceTimersByTimeAsync(3100);
    expect(controls.props("visible")).toBe(false);
    window.dispatchEvent(new KeyboardEvent("keydown", { key: " " }));
    await flushPromises();
    await video.trigger("pause");
    expect(controls.props("visible")).toBe(true);
    expect(player.find('[data-feedback="pause"]').exists()).toBe(true);
    await vi.advanceTimersByTimeAsync(800);
    expect(player.find("[data-feedback]").exists()).toBe(false);
    controls.vm.$emit("toggle-play");
    await video.trigger("play");
    await player.trigger("mouseleave");
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
    await flushPromises();
    expect(controls.props("visible")).toBe(true);
    expect(player.find('[data-feedback="forward"]').exists()).toBe(true);
    controls.vm.$emit("seek", 0);
    await flushPromises();
    expect(player.find('[data-feedback="rewind"]').exists()).toBe(true);
});

it("requests fullscreen on the persistent player view so it survives episode changes", async () => {
    const player = await openPlayer();
    const view = document.createElement("div");
    view.className = "player-view";
    view.requestFullscreen = vi.fn().mockResolvedValue(undefined);
    view.appendChild(player.element);
    await player.get("video").trigger("dblclick");
    expect(view.requestFullscreen).toHaveBeenCalledOnce();
});

it("previews six rapid jumps and seeks the direct stream only once", async () => {
    vi.useFakeTimers();
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ PlayMethod: "DirectPlay", DirectStreamUrl: "/direct" }],
    } as never);
    const player = await openPlayer();
    const video = player.get("video");
    Object.defineProperty(video.element, "duration", { value: 120 });
    await video.trigger("loadedmetadata");
    const writes = vi.spyOn(video.element, "currentTime", "set");
    for (let press = 0; press < 6; press++) {
        window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
        await vi.advanceTimersByTimeAsync(100);
    }
    const controls = player.getComponent(PlayerControls);
    expect(controls.props("displayCurrentTime")).toBe(60);
    expect(controls.props("progressPercent")).toBe(50);
    expect(player.get('[data-feedback="forward"]').text()).toContain("+60 s");
    expect(writes).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(150);
    expect(writes).toHaveBeenCalledExactlyOnceWith(60);
    expect(controls.props("displayCurrentTime")).toBe(60);
});

it("cancels opposite jumps and never applies pending jumps after unmount", async () => {
    vi.useFakeTimers();
    const player = await openPlayer();
    const key = (key: string) => window.dispatchEvent(new KeyboardEvent("keydown", { key }));
    key("ArrowRight");
    key("ArrowLeft");
    await vi.advanceTimersByTimeAsync(500);
    expect(media.startRemux).toHaveBeenCalledTimes(1);
    key("ArrowRight");
    player.unmount();
    wrapper = undefined;
    await vi.advanceTimersByTimeAsync(500);
    expect(media.startRemux).toHaveBeenCalledTimes(1);
});

it("replaces a pending keyboard jump with the exact slider target", async () => {
    vi.useFakeTimers();
    const player = await openPlayer();
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
    player.getComponent(PlayerControls).vm.$emit("seek", 75);
    await flushPromises();
    await vi.advanceTimersByTimeAsync(500);
    expect(media.startRemux).toHaveBeenCalledTimes(2);
    expect(media.startRemux).toHaveBeenLastCalledWith(1, expect.objectContaining({ startTime: 75 }));
});

it("resumes a queued rewind across the native pause and ended events", async () => {
    vi.useFakeTimers();
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({
        MediaSources: [{ PlayMethod: "DirectPlay", DirectStreamUrl: "/direct" }],
    } as never);
    const player = await openPlayer();
    const video = player.get("video");
    Object.defineProperty(video.element, "duration", { value: 120 });
    await video.trigger("loadedmetadata");
    await video.trigger("canplay");
    await video.trigger("play");
    vi.mocked(HTMLMediaElement.prototype.play).mockClear();
    video.element.currentTime = 119.9;
    await video.trigger("timeupdate");
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft" }));
    Object.defineProperty(video.element, "ended", { configurable: true, value: true });
    await video.trigger("pause");
    await video.trigger("ended");
    await vi.advanceTimersByTimeAsync(250);
    expect(video.element.currentTime).toBeCloseTo(109.9);
    expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce();
    expect(player.emitted("ended")).toBeUndefined();
});

it("keeps a newer jump when a replacement direct source attaches and loads metadata", async () => {
    vi.useFakeTimers();
    const player = await openPlayer();
    const video = player.get("video");
    video.element.currentTime = 12;
    await video.trigger("timeupdate");
    let resolveInfo!: (value: never) => void;
    vi.mocked(media.getPlaybackInfo).mockReturnValueOnce(
        new Promise((resolve) => {
            resolveInfo = resolve;
        }),
    );
    player.getComponent(PlayerControls).vm.$emit("select-resolution", original);
    await flushPromises();
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
    resolveInfo({ MediaSources: [{ PlayMethod: "DirectPlay", DirectStreamUrl: "/direct" }] } as never);
    await flushPromises();
    await vi.advanceTimersByTimeAsync(250);
    Object.defineProperty(video.element, "duration", { value: 3600 });
    await video.trigger("loadedmetadata");
    expect(video.element.currentTime).toBe(22);
});

describe("server restart", () => {
    it("keeps the absolute resume position when native HLS fails before metadata", async () => {
        vi.useFakeTimers();
        vi.spyOn(console, "error").mockImplementation(() => {});
        vi.spyOn((await import("hls.js")).default, "isSupported").mockReturnValue(false);
        vi.spyOn(HTMLMediaElement.prototype, "canPlayType").mockReturnValue("probably");
        const player = await openPlayer({ user_view: { position_seconds: 923 } });
        const video = player.get("video");
        expect(hlsPlayers).toHaveLength(0);
        Object.defineProperty(video.element, "error", { value: { code: 2, MEDIA_ERR_NETWORK: 2 } });
        await video.trigger("error");
        await vi.advanceTimersByTimeAsync(500);
        await flushPromises();
        expect(media.startRemux).toHaveBeenCalledTimes(2);
        expect(media.startRemux).toHaveBeenLastCalledWith(1, expect.objectContaining({ startTime: 923 }));
    });

    it("rewinds in an already buffered HLS range without contacting the server", async () => {
        const player = await openPlayer();
        const video = player.get("video");
        video.element.currentTime = 60;
        await video.trigger("timeupdate");
        Object.defineProperty(video.element, "buffered", { value: { length: 1, start: () => 29, end: () => 70 } });
        vi.mocked(media.getHlsStatus).mockClear();
        player.findComponent(PlayerControls).vm.$emit("seek", 30);
        await flushPromises();
        expect(media.getHlsStatus).not.toHaveBeenCalled();
        expect(media.startRemux).toHaveBeenCalledOnce();
        expect(video.element.currentTime).toBe(30);
    });

    it("keeps the HLS buffer, then replaces a lost encoder at the last played frame", async () => {
        vi.useFakeTimers();
        vi.spyOn(console, "error").mockImplementation(() => {});
        const player = await openPlayer();
        const video = player.get("video");
        const hls = hlsPlayers[0];
        hls.listeners.get("buffer")?.();
        Object.defineProperties(video.element, {
            readyState: { value: 4 },
            buffered: { value: { length: 1, start: () => 0, end: () => 60 } },
        });
        video.element.currentTime = 31;
        await video.trigger("timeupdate");
        hls.listeners.get("error")?.(null, { fatal: true, type: "network", response: { code: 502 } });
        await vi.advanceTimersByTimeAsync(2000);
        expect(hls.destroyed).toBe(false);
        expect(media.startRemux).toHaveBeenCalledOnce();
        video.element.currentTime = 59;
        vi.mocked(playbackSessions.heartbeat).mockRejectedValueOnce({ status: 410 });
        await vi.advanceTimersByTimeAsync(500);
        await flushPromises();
        expect(media.startRemux).toHaveBeenLastCalledWith(1, expect.objectContaining({ startTime: 59 }));
        expect(media.stopHls).not.toHaveBeenCalled();
        expect(playbackSessions.create).toHaveBeenCalledOnce();
    });

    it("waits for the server before reloading direct play and preserves pause", async () => {
        vi.useFakeTimers();
        vi.spyOn(console, "error").mockImplementation(() => {});
        vi.mocked(media.getPlaybackInfo).mockResolvedValue({
            MediaSources: [{ PlayMethod: "DirectPlay", DirectStreamUrl: "/direct" }],
        } as never);
        const player = await openPlayer();
        const video = player.get("video");
        await video.trigger("loadedmetadata");
        await video.trigger("canplay");
        await video.trigger("play");
        vi.mocked(HTMLMediaElement.prototype.play).mockClear();
        video.element.currentTime = 123;
        await video.trigger("timeupdate");
        await video.trigger("pause");
        await flushPromises();
        Object.defineProperty(video.element, "error", { value: { code: 2, MEDIA_ERR_NETWORK: 2 } });
        const loads = vi.mocked(HTMLMediaElement.prototype.load);
        loads.mockClear();
        vi.mocked(playbackSessions.heartbeat)
            .mockRejectedValueOnce({ status: 503 })
            .mockRejectedValueOnce(new TypeError());
        await video.trigger("error");
        await vi.advanceTimersByTimeAsync(1500);
        expect(loads).not.toHaveBeenCalled();
        await vi.advanceTimersByTimeAsync(500);
        expect(loads).toHaveBeenCalledOnce();
        video.element.currentTime = 0;
        await video.trigger("loadedmetadata");
        await video.trigger("canplay");
        expect(video.element.currentTime).toBe(123);
        expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();
        expect(media.startTranscode).not.toHaveBeenCalled();
    });

    it("never revives playback after an admin stop during recovery", async () => {
        vi.useFakeTimers();
        vi.spyOn(console, "error").mockImplementation(() => {});
        const player = await openPlayer();
        vi.mocked(playbackSessions.heartbeat).mockResolvedValueOnce({ kicked: true } as never);
        hlsPlayers[0].listeners.get("error")?.(null, { fatal: true, type: "network" });
        await vi.advanceTimersByTimeAsync(5000);
        expect(media.startRemux).toHaveBeenCalledOnce();
        expect(player.findComponent(PlayerStatusOverlays).props("errorMessage")).toBe("player.kickedByAdmin");
    });
});
