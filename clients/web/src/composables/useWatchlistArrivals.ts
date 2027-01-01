import { onScopeDispose, type Ref, ref, watch } from "vue";
import { watchlist } from "@/api/client";
import { useCatalogueRefresh } from "@/composables/useActivity";

const revision = ref(0);
export function notifyWatchlistChange() {
    revision.value++;
}

export function useWatchlistArrivals(user: Readonly<Ref<{ id: number | string } | null | undefined>>) {
    const count = ref(0);
    const refresh = ref(0);
    useCatalogueRefresh(() => refresh.value++);
    // Acknowledgements on another device need not change the catalogue revision.
    const recheck = () => {
        if (!document.hidden) refresh.value++;
    };
    document.addEventListener("visibilitychange", recheck);
    const timer = setInterval(recheck, 60_000);
    onScopeDispose(() => {
        clearInterval(timer);
        document.removeEventListener("visibilitychange", recheck);
    });
    watch(
        [() => user.value?.id, revision, refresh],
        async ([id], previous, cleanup) => {
            if (previous?.[0] !== id) count.value = 0;
            if (!id) return;
            const request = new AbortController();
            cleanup(() => request.abort());
            try {
                const result = await watchlist.followed(0, 0, request.signal);
                if (!request.signal.aborted) count.value = result.arrivals;
            } catch {
                // A temporary connection failure should not clear a confirmed notification.
            }
        },
        { immediate: true },
    );
    return count;
}
