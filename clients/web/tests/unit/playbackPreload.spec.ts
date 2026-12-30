import { expect, it, vi } from "vitest";
import { effectScope, nextTick, ref } from "vue";
import { type MediaFile, media } from "@/api/client";
import { preloadWindow, usePlaybackPreload } from "@/composables/usePlaybackPreload";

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
        await vi.advanceTimersByTimeAsync(1200);
        id.value = 4;
        await nextTick();
        await vi.advanceTimersByTimeAsync(1400);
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
