import { expect, it, vi } from "vitest";
import { effectScope, nextTick, ref } from "vue";
import { type MediaFile, media } from "@/api/client";
import { preloadWindow, usePlaybackPreload } from "@/composables/usePlaybackPreload";
import { trackPlaybackClose } from "@/services/playbackBuffer";

vi.mock("@/api/client", () => ({
    media: { prepare: vi.fn().mockResolvedValue(null), cancelPreparation: vi.fn().mockResolvedValue(null) },
}));
vi.mock("@/services/deviceProfile", () => ({
    buildPlaybackProfile: async () => ({ profile: {}, allowVideoStreamCopy: true }),
}));

it("primes only the settled selection and cancels its own token on departure", async () => {
    vi.useFakeTimers();
    const scope = effectScope();
    try {
        const id = ref(3);
        scope.run(() =>
            usePlaybackPreload(() => ({
                id: id.value,
                file: { id: id.value } as MediaFile,
                position: 23,
                tracks: { audio: 2 },
            })),
        );
        await vi.advanceTimersByTimeAsync(150);
        id.value = 4;
        await nextTick();
        await vi.advanceTimersByTimeAsync(100);
        expect(media.prepare).not.toHaveBeenCalled();
        await vi.advanceTimersByTimeAsync(100);
        expect(media.prepare).toHaveBeenCalledWith(
            4,
            expect.any(String),
            expect.objectContaining({ AudioStreamIndex: 2, StartTimeSeconds: 23 }),
        );
        scope.stop();
        expect(media.cancelPreparation).toHaveBeenCalledWith(vi.mocked(media.prepare).mock.calls[0][1]);
    } finally {
        scope.stop();
        vi.useRealTimers();
    }
});

it("targets the minute before credits and the final minute", () => {
    expect(preloadWindow(0, 0)).toBe(false);
    expect(preloadWindow(20, 300, 90)).toBe(false);
    expect(preloadWindow(30, 300, 90)).toBe(true);
    expect(preloadWindow(110, 300, 90)).toBe(false);
    expect(preloadWindow(240, 300)).toBe(true);
});

it("prepares a detail opened in a background tab when it becomes visible", async () => {
    vi.useFakeTimers();
    const scope = effectScope();
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    vi.mocked(media.prepare).mockClear();
    try {
        scope.run(() => usePlaybackPreload(() => ({ id: 8, file: { id: 8 } as MediaFile, position: 0 })));
        await vi.advanceTimersByTimeAsync(2000);
        expect(media.prepare).not.toHaveBeenCalled();
        hidden.mockReturnValue(false);
        document.dispatchEvent(new Event("visibilitychange"));
        await vi.advanceTimersByTimeAsync(600);
        expect(media.prepare).toHaveBeenCalledOnce();
    } finally {
        scope.stop();
        hidden.mockRestore();
        vi.useRealTimers();
    }
});

it("waits for the outgoing encoder without reviving an abandoned detail", async () => {
    vi.useFakeTimers();
    vi.mocked(media.prepare).mockClear();
    const scope = effectScope();
    const id = ref(3);
    let release = () => {};
    trackPlaybackClose(
        new Promise<void>((resolve) => {
            release = resolve;
        }),
    );
    try {
        scope.run(() => usePlaybackPreload(() => ({ id: id.value, file: { id: id.value } as MediaFile, position: 0 })));
        await vi.advanceTimersByTimeAsync(500);
        id.value = 4;
        await nextTick();
        await vi.advanceTimersByTimeAsync(500);
        expect(media.prepare).not.toHaveBeenCalled();
        release();
        await vi.advanceTimersByTimeAsync(0);
        expect(media.prepare).toHaveBeenCalledOnce();
        expect(vi.mocked(media.prepare).mock.calls[0][0]).toBe(4);
    } finally {
        release();
        scope.stop();
        vi.useRealTimers();
    }
});
