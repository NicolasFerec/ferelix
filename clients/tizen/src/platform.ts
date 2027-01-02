declare global {
    interface Window {
        webapis?: {
            avinfo?: { isHdrTvSupport(): boolean };
            productinfo?: { isUdPanelSupported(): boolean };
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
    };
}
