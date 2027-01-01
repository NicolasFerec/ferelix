import { beforeEach, expect, it, vi } from "vitest";
import { media, playbackSessions } from "@/api/client";
import { playbackSource, usePlaybackSession } from "@/composables/usePlaybackSession";

vi.mock("@/api/client", () => ({
    media: { getPlaybackInfo: vi.fn() },
    playbackSessions: { create: vi.fn(), heartbeat: vi.fn(), end: vi.fn(), endKeepalive: vi.fn() },
}));
beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(playbackSessions.create).mockResolvedValue({ id: "one", media_access_token: "scoped" } as never);
    vi.mocked(playbackSessions.end).mockResolvedValue();
    vi.mocked(media.getPlaybackInfo).mockResolvedValue({ MediaSources: [{ PlayMethod: "DirectPlay" }] } as never);
});
it("keeps a single generation and grant across decoder changes", async () => {
    const lease = usePlaybackSession();
    const { signal } = new AbortController();
    await lease.open({ mediaFileId: 9 }, signal);
    await lease.open({ mediaFileId: 9 }, signal);
    expect(playbackSessions.create).toHaveBeenCalledOnce();
    expect(lease.access.value).toEqual({ sessionId: "one", token: "scoped" });
    for (const generation of [1, 2]) {
        const info = await lease.negotiate(9, {} as never, { signal });
        expect(playbackSource(info).PlayMethod).toBe("DirectPlay");
        expect(media.getPlaybackInfo).toHaveBeenLastCalledWith(
            9,
            {},
            expect.objectContaining({ playbackGeneration: generation, playbackSessionId: "one" }),
        );
        expect(lease.nextGeneration()).toBe(generation);
        await lease.heartbeat({ positionSeconds: 10, isPaused: false });
        expect(playbackSessions.heartbeat).toHaveBeenLastCalledWith(
            "one",
            expect.objectContaining({ playbackGeneration: generation }),
        );
    }
    await Promise.all([lease.close(), lease.close()]);
    expect(playbackSessions.end).toHaveBeenCalledOnce();
    expect(lease.access.value).toBeUndefined();
});
it("continues an already buffered generation and closes a late grant on cancellation", async () => {
    const lease = usePlaybackSession();
    const controller = new AbortController();
    await lease.open({ mediaFileId: 9, preparedSessionId: "hot" }, controller.signal, "buffered");
    expect(lease.access.value?.token).toBe("buffered");
    expect(lease.nextGeneration()).toBe(2);
    await lease.close(true);
    expect(playbackSessions.endKeepalive).toHaveBeenCalledWith("one");
    const start = lease.open({ mediaFileId: 9 }, controller.signal);
    controller.abort();
    await expect(start).rejects.toMatchObject({ name: "AbortError" });
    expect(playbackSessions.end).toHaveBeenCalledOnce();
    expect(lease.id.value).toBeNull();
});
