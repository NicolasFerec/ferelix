import type { DeviceProfile } from "./deviceProfile";

type Status = {
    videoWidth: number;
    id: string;
    time: number;
    duration: number;
    cacheSeconds?: number;
    events: string[];
    paused: boolean;
};
interface Desktop {
    info(): Promise<{ server: string; platform: string; capabilities: string[] }>;
    connect(base: string): Promise<void>;
    discover(broadcast: Uint8Array, dns: Uint8Array): Promise<{ address: string; bytes: Uint8Array }[]>;
    play(source: Record<string, unknown>): Promise<void>;
    listen(receive: (state: Status) => void): () => void;
    control(id: string, key: string, value?: number | boolean): Promise<boolean>;
}
declare global {
    interface Window {
        ferelixDesktop?: Desktop;
    }
}
export const desktop = window.ferelixDesktop;
export const passthroughKey = "ferelix.desktop.passthrough";

export async function changeDesktopServer(message: string) {
    if (!desktop || !confirm(message)) return;
    await desktop.connect("");
    sessionStorage.clear();
    sessionStorage.setItem("ferelix.launched", "1");
    localStorage.clear();
    location.replace("/");
}

export function nativeProfile(web: DeviceProfile, decoders: string[], platform: string) {
    const codecs = decoders.join(",");
    return {
        ...web,
        Id: "ferelix-" + platform,
        Name: "Ferelix Desktop " + platform,
        Identification: { ...web.Identification, FriendlyName: "Ferelix Desktop", ModelName: platform },
        SelectEmbeddedAudio: true,
        DirectPlayProfiles: [
            {
                Type: "Video" as const,
                Container: "mp4,mkv,avi,mov,webm,m4v,flv,wmv,ts,m2ts",
                VideoCodec: codecs,
                AudioCodec: codecs,
            },
        ],
        DirectPlayCodecProfiles: [],
        SubtitleProfiles: [
            "srt",
            "subrip",
            "ass",
            "ssa",
            "webvtt",
            "vtt",
            "pgs",
            "hdmv_pgs_subtitle",
            "dvd_subtitle",
            "vobsub",
            "dvb_subtitle",
            "mov_text",
            "text",
        ].map((Format) => ({ Format, Method: "Embed" })),
    };
}

// Adapt only the active DirectPlay surface. Restore the original DOM methods
// before hls.js takes over, including on an aborted transition.
export function attachNative(
    video: HTMLVideoElement,
    source: Record<string, unknown>,
    failed: (network?: boolean) => void,
) {
    if (!desktop) throw Error("Native player unavailable");
    const id = crypto.randomUUID();
    const control = (key: string, value?: number | boolean) => desktop.control(id, key, value);
    let time = Number(source.position),
        videoWidth = 0,
        duration = 0,
        bufferedEnd = 0,
        ended = false,
        paused = true,
        ready = false;
    const emit = (event: string) => video.dispatchEvent(new Event(event));
    const properties: PropertyDescriptorMap = {
        currentTime: {
            get: () => time,
            set: (next: number) => {
                if (next < duration) ended = false;
                time = next;
                bufferedEnd = 0;
                emit("progress");
                void control("seek", next);
            },
        },
        buffered: {
            get: () => {
                const start = time;
                const end = bufferedEnd;
                return { length: end > start ? 1 : 0, start: () => start, end: () => end };
            },
        },
        videoWidth: { get: () => videoWidth },
        duration: { get: () => duration },
        paused: { get: () => paused },
        ended: { get: () => ended },
        readyState: { get: () => (ready ? 4 : 0) },
        play: {
            value: async () => {
                await control("pause", false);
            },
        },
        pause: {
            value: () => {
                void control("pause", true);
            },
        },
    };
    for (const [key, descriptor] of Object.entries(properties))
        Object.defineProperty(video, key, { ...descriptor, configurable: true });
    const volume = () => {
        void control("volume", video.volume);
        void control("mute", video.muted);
    };
    video.addEventListener("volumechange", volume);
    document.documentElement.classList.add("native-video");
    const off = desktop.listen((state) => {
        if (state.id !== id) return;
        if (state.events.includes("close")) {
            emit("native-close");
            return;
        }
        if (state.events.includes("network")) {
            failed(true);
            return;
        }
        if (state.events.includes("error")) {
            failed();
            return;
        }
        videoWidth = state.videoWidth;
        duration = state.duration || duration;
        if (state.events.includes("loaded")) {
            ready = true;
            emit("loadedmetadata");
            emit("canplay");
        }
        if (!ready) return;
        const completed = state.events.includes("ended");
        if (completed) {
            ended = true;
            time = duration;
        }
        if (paused !== state.paused) {
            paused = state.paused;
            emit(paused ? "pause" : "play");
            if (!paused) emit("playing");
        }
        if (completed) {
            emit("ended");
        } else if (!ended && time !== state.time) {
            time = state.time;
            emit("timeupdate");
        }
        const end = Math.min(duration, time + Math.max(0, state.cacheSeconds ?? 0));
        if (bufferedEnd !== end || !paused) {
            bufferedEnd = end;
            emit("progress");
        }
    });
    let disposed = false;
    desktop
        .play({
            ...source,
            id,
            volume: video.volume,
            muted: video.muted,
            passthrough: localStorage.getItem(passthroughKey) === "1",
        })
        .catch(() => {
            if (!disposed) failed();
        });
    return {
        control,
        dispose() {
            disposed = true;
            off();
            video.removeEventListener("volumechange", volume);
            for (const key of Object.keys(properties)) Reflect.deleteProperty(video, key);
            document.documentElement.classList.remove("native-video");
            void control("stop");
        },
    };
}
