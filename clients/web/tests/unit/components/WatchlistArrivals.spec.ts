import { flushPromises } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { effectScope, ref } from "vue";
import { watchlist } from "@/api/client";
import { notifyWatchlistChange, useWatchlistArrivals } from "@/composables/useWatchlistArrivals";

vi.mock("@/api/client", () => ({ watchlist: { followed: vi.fn() } }));
vi.mock("@/composables/useActivity", () => ({ useCatalogueRefresh: vi.fn() }));

it("refreshes arrivals from other devices, keeps confirmed counts on error and resets on account change", async () => {
    vi.useFakeTimers();
    const scope = effectScope();
    const user = ref({ id: 1 });
    const read = vi.mocked(watchlist.followed);
    read.mockResolvedValueOnce({ titles: [], arrivals: 2, has_more: true })
        .mockRejectedValueOnce(new Error("offline"))
        .mockResolvedValueOnce({ titles: [], arrivals: 1, has_more: true })
        .mockRejectedValueOnce(new Error("offline"));
    try {
        const count = scope.run(() => useWatchlistArrivals(user));
        await flushPromises();
        expect(count?.value).toBe(2);
        notifyWatchlistChange();
        await flushPromises();
        expect(count?.value).toBe(2);
        await vi.advanceTimersByTimeAsync(60_000);
        expect(count?.value).toBe(1);
        user.value = { id: 2 };
        await flushPromises();
        expect(count?.value).toBe(0);
        scope.stop();
        await vi.advanceTimersByTimeAsync(60_000);
        expect(read).toHaveBeenCalledTimes(4);
    } finally {
        scope.stop();
        vi.useRealTimers();
    }
});
