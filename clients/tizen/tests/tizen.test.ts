// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import { createRouter, createMemoryHistory } from "vue-router";
import { createApp, nextTick } from "vue";
import { createI18n } from "vue-i18n";
import wordmark from "../../web/public/assets/brand/ferelix-wordmark.svg";
import App from "../../web/src/tv/TvLayout.vue";
import { account } from "@/services/accounts";
import { items, libraries, getAccessToken, client } from "@/api/client";
import {
    accounts,
    initializeAccounts,
    ensureAccess,
    select,
    accept,
    active,
    origin,
} from "../../web/src/services/viewerAccounts";
import { capabilities } from "../src/platform";
import { engine } from "../../web/src/tv/htmlVideo";
import { parseVtt } from "../../web/src/tv/subtitles";
import { samsung } from "../src/samsung";
import { configure } from "../../web/src/tv/runtime";
import { profile, type FileInfo } from "../src/profile";
import { playback } from "../../web/src/tv/playback";
import { artwork, scoped } from "@/api/mediaUrls";
import type { Schema } from "../../web/src/tv/media";
import { move, keyName } from "../../web/src/tv/navigation";
import fr from "../../web/src/tv/fr.json";
import en from "../../web/src/tv/en.json";

configure(samsung);
const server = "https://media.test";
const grant = {
    session_id: "tv",
    user: { username: "test" },
    access_token: "access",
    refresh_token: "refresh",
    scope: "viewer",
} as Schema["TokenResponse"];
const file = {
    id: 1,
    duration: 3600,
    file_extension: ".mkv",
    video_tracks: [
        { codec: "hevc", stream_index: 0, width: 3840, height: 2160, bit_depth: 10, hdr10_plus: true },
    ],
    audio_tracks: [{ stream_index: 1, codec: "aac" }],
} as FileInfo;
function mockTV() {
    window.webapis = {
        productinfo: { isUdPanelSupported: () => true },
        avinfo: { isHdrTvSupport: () => true },
    };
    const video = document.createElement("video");
    video.play = vi.fn(async () => {
        video.dispatchEvent(new Event("playing"));
    });
    video.pause = vi.fn();
    video.load = vi.fn();
    const time = (seconds: number) => {
        video.currentTime = seconds;
        video.dispatchEvent(new Event("timeupdate"));
    };
    return { video, time };
}
afterEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    accounts.value = [];
    select();
    vi.unstubAllGlobals();
    delete window.webapis;
    document.body.replaceChildren();
});
describe("Samsung TV", () => {
    it.each(["welcome", "catalogue"])("uses the official Ferelix wordmark on %s", async (view) => {
        if (view === "catalogue") {
            accept(server, grant);
            vi.stubGlobal("fetch", async (input: Request | string) => {
                const url = typeof input === "string" ? input : input.url;
                return Response.json(
                    url.endsWith("refresh") ? grant : url.includes("followed") ? { titles: [], arrivals: 0 } : [],
                );
            });
        }
        const app = createApp(App)
            .use(
                createRouter({
                    history: createMemoryHistory(),
                    routes: [{ path: "/", name: "home", component: App }],
                }),
            )
            .use(createI18n({ legacy: false, locale: "fr", messages: { fr } }));
        const root = document.body.appendChild(document.createElement("div"));
        app.mount(root);
        try {
            await nextTick();
            expect(root.querySelector(`.${view} img[alt="Ferelix"]`)?.getAttribute("src")).toBe(wordmark);
        } finally {
            app.unmount();
        }
    });
    it("keeps all controls translated", () => expect(Object.keys(fr).sort()).toEqual(Object.keys(en).sort()));
    it("keeps session and account tokens on their own origin", () => {
        expect(origin(server + "/")).toBe(server);
        expect(() => origin("https://foo:bar@host")).toThrow();
        expect(() => origin("javascript:alert(1)")).toThrow();
        expect(artwork(server, "//other.test/img", "access")).toBeUndefined();
        expect(() => scoped(server, "/\\other.test/api/v1/file", "p", "token")).toThrow();
        expect(scoped(server, "/api/v1/stream/2?session_id=p", "p", "token")).toBe(
            server + "/api/v1/stream/2?session_id=p&media_token=token",
        );
    });
    it("does not send credentials to a previous server after switching accounts", async () => {
        accept(server, grant);
        const first = client;
        accept("https://other.test/library", { ...grant, session_id: "second", access_token: "new" });
        const fetcher = vi.fn(async (_request: Request) => Response.json([]));
        vi.stubGlobal("fetch", fetcher);
        await expect(first.GET("/api/v1/libraries")).rejects.toThrow();
        expect(fetcher).not.toHaveBeenCalled();
        await libraries.getLibraries();
        const [request] = fetcher.mock.calls[0];
        expect(request.url).toBe("https://other.test/library/api/v1/libraries");
        expect(request.headers.get("Authorization")).toBe("Bearer new");
        expect(request.redirect).toBe("error");
    });
    it("shares a rotating refresh and forgets revoked accounts", async () => {
        accept(server, { ...grant, access_token: "" });
        initializeAccounts();
        const fetcher = vi.fn(async (url: string) =>
            Response.json(
                typeof url === "string" && url.endsWith("refresh")
                    ? { ...grant, access_token: "new", refresh_token: "next" }
                    : [],
            ),
        );
        vi.stubGlobal("fetch", fetcher);
        await Promise.all([
            ensureAccess().then(() => items.list({})),
            ensureAccess().then(() => libraries.getLibraries()),
        ]);
        expect(fetcher).toHaveBeenCalledTimes(3);
        expect(account()?.refresh_token).toBe("next");
        expect(getAccessToken()).toBe("new");
        fetcher.mockImplementation(async () => new Response(null, { status: 401 }));
        await expect(items.list({})).rejects.toThrow();
        expect(active.value).toBeUndefined();
    });
    it("probes the actual video and audio tracks independently without a model list", async () => {
        mockTV();
        const decodingInfo = vi.fn(async ({video}: MediaDecodingConfiguration) => ({
            supported: !!video, smooth: (video?.framerate ?? 0) <= 60,
        }));
        vi.stubGlobal("navigator", {mediaCapabilities: {decodingInfo}});
        expect(capabilities()).toEqual({ hdr: true, uhd: true });
        expect(await profile(file, 1, -1, 0, false)).toMatchObject({
            AllowVideoStreamCopy: true, AllowAudioStreamCopy: false, EnableDirectPlay: false,
        });
        const fast = { ...file, video_tracks: file.video_tracks.map((track) => ({ ...track, fps: 120 })) };
        for (const fallback of [false, true]) {
            const request = await profile(fast, 1, -1, 0, fallback);
            expect(request.AllowVideoStreamCopy).toBe(false);
            expect(request.DeviceProfile.CodecProfiles[0].Conditions).toContainEqual({
                Property: "VideoFramerate", Condition: "LessThanEqual", Value: "60", IsRequired: true,
            });
        }
        expect(await profile(file, 1, -1, 0, true)).toMatchObject({
            AllowVideoStreamCopy: false, AllowAudioStreamCopy: false, RequestedResolution: { height: 1080 },
        });
        expect((await profile(file, 1, -1, 0, false, { hdr: false, uhd: true })).AllowVideoStreamCopy).toBe(false);
        expect(await profile(file, 2, 3, 720, false)).toMatchObject({
            AudioStreamIndex: 2, SubtitleStreamIndex: 3, RequestedResolution: { width: 1280 },
        });
    });
    it("probes the server's preferred audio unless an explicit track overrides it", async () => {
        mockTV();
        const decodingInfo = vi.fn(async () => ({ supported: true, smooth: true }));
        vi.stubGlobal("navigator", { mediaCapabilities: { decodingInfo } });
        const movie = {
            ...file, default_audio_stream_index: 3,
            audio_tracks: [
                { ...file.audio_tracks[0], is_default: true },
                { ...file.audio_tracks[0], stream_index: 3, is_default: false, codec: "eac3", channels: 6 },
            ],
        };
        const automatic = await profile(movie, -1, -1, 0, false);
        expect(automatic.AudioStreamIndex).toBeUndefined();
        expect(automatic.DeviceProfile.HlsProfiles).toContainEqual(expect.objectContaining({ AudioCodec: "aac,eac3" }));
        expect(decodingInfo).toHaveBeenCalledWith(expect.objectContaining({
            audio: expect.objectContaining({ channels: "6", contentType: 'audio/mp4; codecs="ec-3"' }),
        }));
        const explicit = await profile(movie, 1, -1, 0, false);
        expect(explicit.DeviceProfile.DirectPlayProfiles[0].AudioCodec).toBe("aac");
        decodingInfo.mockResolvedValue({ supported: true, smooth: false });
        expect((await profile(movie, -1, -1, 0, true)).DeviceProfile.CodecProfiles[0].Conditions[0].Value).toBe("30");
    });
    it("keeps the HDR10 base of DV 10.1 only with local AV1 support", async () => {
        mockTV();
        const decodingInfo = vi.fn(async () => ({supported: true, smooth: true}));
        vi.stubGlobal("navigator", {mediaCapabilities: {decodingInfo}});
        const track = { ...file.video_tracks[0], codec: "av1", dv_profile: 10, dv_compatibility: 1, color_transfer: "smpte2084", fps: 24 };
        const movie = { ...file, video_tracks: [track], audio_tracks: [{ ...file.audio_tracks[0], codec: "opus", channels: 6 }] };
        const request = await profile(movie, 1, -1, 0, false);
        expect(request.AllowVideoStreamCopy).toBe(true);
        expect(request.RequestedResolution).toBeUndefined();
        expect(request.EnableDirectPlay).toBe(true);
        expect(request.DeviceProfile.DirectPlayProfiles).toEqual([
            { Type: "Video", Container: "mkv", VideoCodec: "av1", AudioCodec: "opus" },
        ]);
        expect(request.DeviceProfile.HlsProfiles).toContainEqual(expect.objectContaining({VideoCodec:"av1",AudioCodec:"aac"}));
        expect(decodingInfo).toHaveBeenCalledWith(expect.objectContaining({video: expect.objectContaining({
            width:3840,height:2160,framerate:24,transferFunction:"pq",contentType:expect.stringContaining("av01.0.12M.10"),
        })}));
        decodingInfo.mockResolvedValue({supported:false,smooth:false});
        expect((await profile(movie, 1, -1, 0, false)).AllowVideoStreamCopy).toBe(false);
        decodingInfo.mockResolvedValue({supported:true,smooth:true});
        track.dv_compatibility = 0;
        expect((await profile(movie, 1, -1, 0, false)).AllowVideoStreamCopy).toBe(false);
    });
    it("bounds unresponsive local decoder queries and preserves a recovery output", async () => {
        vi.useFakeTimers();
        try {
            mockTV();
            vi.stubGlobal("navigator", {mediaCapabilities: {decodingInfo: () => new Promise(() => {})}});
            const request = profile(file, 1, -1, 0, false);
            await vi.advanceTimersByTimeAsync(2000);
            expect(await request).toMatchObject({
                EnableDirectPlay: false, AllowVideoStreamCopy: false,
                DeviceProfile: { HlsProfiles: [{ VideoCodec: "h264", AudioCodec: "aac" }] },
            });
        } finally {
            vi.useRealTimers();
        }
    });
    it("starts at the requested time and ignores a rejected play promise after replacing a source", async () => {
        const { video } = mockTV();
        let reject!: () => void;
        vi.mocked(video.play).mockImplementationOnce(() => new Promise<void>((_, fail) => { reject = fail; }));
        const events = { time: vi.fn(), end: vi.fn(), error: vi.fn(), buffering: vi.fn() };
        const device = engine(video);
        device.open("a", 10, false, events, false);
        expect(video.currentTime).toBe(10);
        device.open("b", 20, true, { ...events }, false);
        reject();
        await Promise.resolve();
        expect(events.error).not.toHaveBeenCalled();
        expect(video.currentTime).toBe(20);
        expect(video.play).toHaveBeenCalledOnce();
        device.close();
        expect(video.hasAttribute("src")).toBe(false);
    });
    it("reports only the buffered interval containing the current time", () => {
        const { video, time } = mockTV();
        const events = { time: vi.fn(), end: vi.fn(), error: vi.fn(), buffering: vi.fn(), bufferedUntil: vi.fn() };
        const device = engine(video);
        device.open("a", 0, false, events, false);
        Object.defineProperty(video, "buffered", { value: { length: 2, start: (i: number) => i * 10, end: (i: number) => i * 10 + 5 } });
        time(2);
        expect(events.bufferedUntil).toHaveBeenLastCalledWith(5);
        time(8);
        expect(events.bufferedUntil).toHaveBeenLastCalledWith(8);
        time(11);
        expect(events.bufferedUntil).toHaveBeenLastCalledWith(15);
        device.close();
    });
    it("handles Back and spatial focus across a row and down a shelf", () => {
        expect(keyName({ keyCode: 10009 } as KeyboardEvent)).toBe("Escape");
        const buttons = [
            [0, 0],
            [150, 0],
            [150, 100],
        ].map(([x, y]) => {
            const b = document.createElement("button");
            document.body.append(b);
            b.getBoundingClientRect = () => new DOMRect(x, y, 100, 50);
            b.getClientRects = () => [b.getBoundingClientRect()] as unknown as DOMRectList;
            b.scrollIntoView = vi.fn();
            return b;
        });
        buttons[0].focus();
        move("ArrowRight");
        expect(document.activeElement).toBe(buttons[1]);
        move("ArrowDown");
        expect(document.activeElement).toBe(buttons[2]);
    });
    it("cancels a stalled metadata request when leaving the player", async () => {
        mockTV();
        accept(server, grant);
        let signal: AbortSignal | undefined;
        vi.stubGlobal("fetch", (request: Request) => new Promise((_resolve, reject) => {
            signal = request.signal;
            request.signal.addEventListener("abort", () => reject(request.signal.reason));
        }));
        const player = playback(document.createElement("video"), 2, 1, 0, vi.fn());
        await vi.waitFor(() => expect(signal).toBeDefined());
        expect(signal?.aborted).toBe(false);
        const closing = player.close();
        expect(signal?.aborted).toBe(true);
        await closing;
    });
    it("serializes direct playback, HLS fallback, heartbeat and shutdown", async () => {
        const { video, time } = mockTV();
        vi.stubGlobal("navigator", {mediaCapabilities: {decodingInfo: async () => ({supported:true, smooth:true})}});
        accept(server, grant);
        const calls: { path: string; method: string; body: Record<string, unknown> }[] = [];
        vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
            if (typeof url !== "string") {
                const req = url as Request;
                init = { method: req.method, body: await req.text() };
                url = req.url;
            }
            const path = new URL(url).pathname.slice(8);
            const body = JSON.parse(String(init.body || "{}"));
            calls.push({ path, method: init.method!, body });
            const data: Record<string, unknown> = {
                "media/1": file,
                "playback-sessions": { id: "s", media_access_token: "key" },
                "playback-info/1": {
                    MediaSources: [{ PlayMethod: body.EnableDirectPlay ? "DirectPlay" : "Transcode" }],
                },
                "start-stream/1": body.EnableDirectPlay
                    ? { url: "/api/v1/stream/1" }
                    : { job_id: "j", playlist_url: "/api/v1/hls/j/playlist.m3u8" },
                "hls/j/status": { status: "running" },
                "playback-sessions/s/heartbeat": { session: { status: "active" } },
            };
            return Response.json(data[path] || {});
        });
        const p = playback(video, 2, 1, 5, vi.fn());
        p.pause(true);
        await vi.waitFor(() => expect(video.currentTime).toBe(5));
        expect(video.play).not.toHaveBeenCalled();
        p.pause(false);
        video.dispatchEvent(new Event("waiting"));
        p.pause(true);
        expect(p.state.paused).toBe(true);
        expect(video.pause).not.toHaveBeenCalled();
        video.dispatchEvent(new Event("playing"));
        expect(video.pause).toHaveBeenCalledOnce();
        p.pause(false);
        video.dispatchEvent(new Event("error"));
        await vi.waitFor(() => expect(video.src).toContain("playlist.m3u8"));
        expect(video.src).toContain("session_id=s&media_token=key");
        time(4);
        expect(p.state.position).toBe(9);
        Object.assign(p.state, { audio: 1, sub: 4, videoIndex: 0 });
        video.dispatchEvent(new Event("error"));
        await vi.waitFor(() => expect(p.state.failed).toBe(true));
        p.start(p.state.position);
        await vi.waitFor(() => expect(video.play).toHaveBeenCalledTimes(4));
        expect(calls.filter((c) => c.path === "playback-info/1").at(-1)?.body).toMatchObject({
            AudioStreamIndex: 1, SubtitleStreamIndex: 4, VideoStreamIndex: 0,
        });
        time(9.0);
        await p.close();
        expect(calls.filter((c) => c.path === "start-stream/1").map((c) => c.body.PlaybackGeneration)).toEqual([
            1, 2, 1,
        ]);
        expect(calls.some((c) => c.method === "HEAD")).toBe(true);
        expect(calls[calls.length - 2].body.position_seconds).toBe(9);
        expect(calls[calls.length - 1]).toMatchObject({ path: "playback-sessions/s", method: "DELETE" });
    });
});

import { segmentAt } from "../../web/src/services/segments";
import { letters, libraryQuery, workLink } from "../../web/src/tv/catalogue";
import { reorder } from "../../web/src/services/viewerAccounts";
describe("TV parity", () => {
    it("normalizes the server without leaking credentials across origins or prefixes", () => {
        expect(origin("media.test:8443/ferelix/")).toBe("https://media.test:8443/ferelix");
        expect(origin("http://media.test")).toBe("http://media.test");
        expect(scoped(server + "/ferelix", "/api/v1/stream/2", "p", "access")).toBe(
            server + "/ferelix/api/v1/stream/2?session_id=p&media_token=access",
        );
        expect(artwork(server + "/ferelix", "/api/v1/poster", "key")).toBe(
            server + "/ferelix/api/v1/poster?api_key=key",
        );
        expect(() => scoped(server + "/ferelix", server + "/outside/api/v1/stream/2", "p", "access")).toThrow();
    });
    it("keeps the active account and its credentials when reordering", () => {
        accept(server, grant);
        accept(server, { ...grant, session_id: "second", access_token: "second-token" });
        reorder(1, -1);
        expect(active.value?.id).toBe("second");
        expect(getAccessToken()).toBe("second-token");
        expect(accounts.value.map((a) => a.id)).toEqual(["tv", "second"]);
    });
    it("keeps absolute track selections distinct from unresolved preferences", async () => {
        mockTV();
        expect((await profile(file, -1, -2, 0, false)).SubtitleStreamIndex).toBeUndefined();
        expect(await profile(file, 3, -1, 0, false)).toMatchObject({ AudioStreamIndex: 3, SubtitleStreamIndex: -1 });
    });
    it("reserves five seconds for credit undo, suppresses re-entry and honors disabled or manual intro", () => {
        const segments: Schema["MediaSegment"][] = [
            { kind: "intro", start_ms: 0, end_ms: 9000, automatic: true },
            { kind: "credits", start_ms: 60000, end_ms: 100000, automatic: true },
        ];
        const prefs = { intro: "off", credits: "auto" } as const;
        const used = new Set<string>();
        expect(segmentAt(segments, prefs, 1, 100, used, false)).toBeUndefined();
        expect(segmentAt(segments, { ...prefs, intro: "ask" }, 1, 100, used, false)).toMatchObject({
            automatic: false,
            to: 9,
        });
        expect(segmentAt(segments, prefs, 60, 100, used, true)?.automatic).toBe(false);
        const result = segmentAt(segments, prefs, 60, 100, used, false)!;
        expect(result).toMatchObject({ automatic: true, to: 94.5 });
        used.add(result.key);
        expect(segmentAt(segments, prefs, 60, 100, used, false)?.automatic).toBe(false);
        expect(segmentAt(segments, prefs, 100, 100, used, false)).toBeUndefined();
    });
    it("retains a configured shelf's sort, seed, repeated genres and alphabet boundaries", () => {
        const query = new URLSearchParams(
            libraryQuery(7, "series", {
                shuffle_seed: 19,
                browse: { catalogue: { genres: ["A", "B"], watched: false }, sort: "random" },
            } as Schema["HomepageRow"]),
        );
        expect(query.getAll("genres")).toEqual(["A", "B"]);
        expect(query.get("watched")).toBe("false");
        expect(query.get("seed")).toBe("19");
        expect(query.get("sort")).toBe("random");
        expect(letters({ A: 4, B: 10 }, true)).toEqual([
            { key: "B", offset: 0 },
            { key: "A", offset: 10 },
        ]);
        expect(workLink({ key: "local:movie:1", title: "A" } as Schema["Work"])).toBeUndefined();
        expect(workLink({ key: "tmdb:movie:1", title: "B" } as Schema["Work"])).toMatchObject({
            kind: "movie",
            id: 1,
        });
    });
});

describe("TV playback choices", () => {
    it("uses the chosen video and burns subtitles only on request", async () => {
        const { playbackProfile, rendering } = await import("../../web/src/tv/delivery");
        const options = {
            ...file,
            video_tracks: [...file.video_tracks!, { ...file.video_tracks![0], stream_index: 7 }],
        };
        try {
            rendering.value.burn = true;
            expect(await playbackProfile(options, 7, 3, 5, 0, false)).toMatchObject({
                VideoStreamIndex: 7,
                AudioStreamIndex: 3,
                SubtitleStreamIndex: 5,
                DeviceProfile: {
                    SubtitleProfiles: expect.arrayContaining([{ Format: "srt", Method: "Encode" }]),
                },
            });
        } finally {
            rendering.value.burn = false;
        }
        expect(await playbackProfile(file, undefined, -1, -2, 0, false)).not.toHaveProperty(
            "DeviceProfile.SubtitleProfiles",
        );
    });
    it.each([0, 600])("respects intro undo and deliberate replay from %i seconds", async (at) => {
        const { video, time } = mockTV();
        accept(server, grant);
        const starts: Record<string, unknown>[] = [];
        vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
            if (typeof url !== "string") {
                const req = url as Request;
                init = { method: req.method, body: await req.text() };
                url = req.url;
            }
            const path = new URL(url).pathname.slice(8);
            if (path === "start-stream/1") starts.push(JSON.parse(String(init.body)));
            const data: Record<string, unknown> = {
                "media/1": file,
                "playback-sessions": { id: "s", media_access_token: "key" },
                "playback-info/1": {
                    MediaSources: [{ PlayMethod: "DirectPlay", AudioStreamIndex: 3, SubtitleStreamIndex: 5 }],
                    MediaSegments: [{ kind: "intro", start_ms: 2000, end_ms: 9000, automatic: true }],
                    SkipPreferences: { intro: "auto", credits: "off" },
                },
                "start-stream/1": { url: "/api/v1/stream/1" },
                "playback-sessions/s/heartbeat": { session: { status: "active" } },
            };
            return Response.json(data[path] || {});
        });
        const p = playback(video, 2, 1, at, vi.fn());
        try {
            await vi.waitFor(() => expect(video.play).toHaveBeenCalledOnce());
            if (at) {
                p.start(3.1);
                await vi.waitFor(() => expect(video.play).toHaveBeenCalledTimes(2));
                time(3.1);
                expect(p.state.undo).toBeUndefined();
                expect(p.state.skip).toBe(9);
                expect(p.state.position).toBe(3.1);
                return;
            }
            time(3.1);
            await vi.waitFor(() => expect(video.play).toHaveBeenCalledTimes(2));
            expect(starts[0]).not.toHaveProperty("SubtitleStreamIndex");
            expect(starts[1]).toMatchObject({ AudioStreamIndex: 3, SubtitleStreamIndex: 5, StartTimeSeconds: 9 });
            time(9.0);
            expect(p.state.undo).toBe(3.1);
            p.start(p.state.undo!);
            await vi.waitFor(() => expect(video.play).toHaveBeenCalledTimes(3));
            time(3.1);
            expect(p.state.undo).toBeUndefined();
            expect(p.state.skip).toBe(9);
            expect(video.load).toHaveBeenCalledTimes(2);
        } finally {
            await p.close();
        }
    });
});
