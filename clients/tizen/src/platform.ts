import type { Events } from "../../web/src/tv/runtime";
interface AVPlay {
    open(url: string): void;
    close(): void;
    play(): void;
    getState?(): string;
    pause(): void;
    setDisplayRect(x: number, y: number, w: number, h: number): void;
    setDisplayMethod(mode: string): void;
    setSilentSubtitle(silent: boolean): void;
    seekTo(ms: number, done: () => void, error: () => void): void;
    prepareAsync(done: () => void, error: () => void): void;
    setListener(listener: {
        oncurrentplaytime: (ms: number) => void;
        onstreamcompleted: () => void;
        onerror: () => void;
        onbufferingstart: () => void;
        onbufferingcomplete: () => void;
        onbufferingprogress: (percent: number) => void;
    }): void;
}
declare global {
    interface Window {
        webapis?: {
            avplay: AVPlay;
            avinfo?: { isHdrTvSupport(): boolean };
            productinfo?: { isUdPanelSupported(): boolean; getRealModel(): string; getModelCode(): string };
        };
        tizen?: {
            application: { getCurrentApplication(): { exit(): void } };
            tvinputdevice: { registerKey(name: string): void };
        };
    }
}
export function register() {
    for (const key of [
        "MediaPlayPause",
        "MediaPlay",
        "MediaPause",
        "MediaStop",
        "MediaFastForward",
        "MediaRewind",
    ]) {
        try {
            window.tizen?.tvinputdevice.registerKey(key);
        } catch {
            /* Key absent on this remote. */
        }
    }
}
export function capabilities() {
    const info = window.webapis?.productinfo;
    function probe<T>(fn: () => T, otherwise: T) {
        try {
            return fn();
        } catch {
            return otherwise;
        }
    }
    return {
        uhd: probe(() => !!info?.isUdPanelSupported(), false),
        hdr: probe(() => !!window.webapis?.avinfo?.isHdrTvSupport(), false),
        av1:
            probe(() => /S95B/i.test(info?.getRealModel() || ""), false) ||
            probe(() => /S95B/i.test(info?.getModelCode() || ""), false),
    };
}
export function engine(_video: HTMLVideoElement) {
    const av = window.webapis?.avplay!;
    if (!av) throw Error("AVPlay unavailable");
    let opened = false;
    let epoch = 0;
    let startup: ReturnType<typeof setTimeout> | undefined;
    function close() {
        clearTimeout(startup);
        epoch++;
        if (!opened) return;
        opened = false;
        if (av) {
            try {
                av.close();
            } catch {
                /* Already released by the OS. */
            }
        }
    }
    function pause(value: boolean) {
        if (!opened) return;
        clearTimeout(startup);
        value ? av!.pause() : av!.play();
    }
    function open(url: string, at: number, paused: boolean, events: Events) {
        close();
        const id = epoch;
        const guard =
            <T extends unknown[]>(fn: (...args: T) => void) =>
            (...args: T) => {
                if (id === epoch) fn(...args);
            };
        const fail = guard(events.error);
        opened = true;
        try {
            try {
                av.open(url);
            } catch (error) {
                // A stale native surface can outlive the previous player, even on first launch.
                if (typeof error !== "object" || !error || !("name" in error) || error.name !== "InvalidStateError") throw error;
                av.close();
                av.open(url);
            }
            try {
                av.setSilentSubtitle(true);
            } catch {
                /* Optional on older players. */
            }
            av.setDisplayRect(0, 0, 1920, 1080);
            av.setDisplayMethod("PLAYER_DISPLAY_MODE_LETTER_BOX");
            let started = false;
            av.setListener({
                oncurrentplaytime: guard((ms) => events.time(ms / 1000)),
                onstreamcompleted: guard(events.end),
                onerror: fail,
                onbufferingstart: guard(() => events.buffering(true)),
                onbufferingprogress: guard((percent) => events.bufferProgress?.(percent)),
                onbufferingcomplete: guard(() => {
                    // Initial buffering may complete before prepareAsync or the initial seek.
                    if (started) events.buffering(false);
                }),
            });
            const play = guard(() => {
                try {
                    av.play();
                    if (paused) av.pause();
                    started = true;
                    // A successful prepare/seek callback does not guarantee playback started.
                    if (!paused && av.getState) {
                        startup = setTimeout(guard(() => {
                            try {
                                const state = av.getState?.();
                                if (state === "READY" || state === "PAUSED") av.play();
                            } catch {
                                fail();
                            }
                        }), 1000);
                    }
                    events.buffering(false);
                } catch {
                    fail();
                }
            });
            av.prepareAsync(
                guard(() => {
                    try {
                        if (at > 0) av.seekTo(Math.round(at * 1000), play, fail);
                        else play();
                    } catch {
                        fail();
                    }
                }),
                fail,
            );
        } catch {
            fail();
        }
    }
    return { open, close, pause };
}
