import { onMounted, onUnmounted, ref, shallowRef } from "vue";
import { useI18n } from "vue-i18n";
import {
    type FollowedCard,
    type HomepageRow,
    type ItemCard,
    items,
    libraries,
    type MediaCardInfo,
    watchlist,
} from "@/api/client";
import { account } from "@/services/accounts";
import { useCatalogueRefresh } from "./useActivity";
import { newSeed } from "./useCatalogueFilters";

// A single in-memory snapshot for back navigation. Never persist credentials
// or restore another session's shelves. Always refresh on entry.
let preview: { session: string; expires: number; rows: HomepageRow[] } | undefined;

export function useHomeRows() {
    const { t } = useI18n();
    const session = account()?.session_id;
    if (!session || preview?.session !== session || preview.expires <= Date.now()) preview = undefined;
    const rows = shallowRef<HomepageRow[]>(preview?.rows ?? []);
    const followed = shallowRef<FollowedCard[]>([]);
    const watchlistItems = shallowRef<MediaCardInfo[]>([]);
    const continueWatchingItems = shallowRef<ItemCard[]>([]);
    const busy = ref(false);
    const loading = ref(!rows.value.length);
    const error = ref("");
    const seed = newSeed();
    let request: AbortController | undefined;
    let loaded = false;

    async function loadRows(background = false) {
        request?.abort();
        const controller = new AbortController();
        request = controller;
        const { signal } = controller;
        const current = () => !signal.aborted && account()?.session_id === session;
        busy.value = true;
        loading.value = !loaded && !rows.value.length;
        error.value = "";
        try {
            const recommendations = libraries.getHomepageRows(signal, seed).then((result) => {
                if (!current()) return;
                rows.value = result.filter((row) => row.items.length);
                if (rows.value.length) loading.value = false;
                if (session) {
                    const stable = rows.value.filter((row) => row.shuffle_seed == null);
                    preview = { session, rows: stable, expires: Date.now() + 30 * 60_000 };
                }
            });
            const resume = items.resume(24, signal).then((result) => {
                if (!loaded && current()) continueWatchingItems.value = result;
                return result;
            });
            const continuation = Promise.all([resume, items.nextUp(24, signal, true)]).then(([active, next]) => {
                if (!current()) return;
                const series = new Set(active.flatMap((item) => (item.series_id ? [item.series_id] : [])));
                continueWatchingItems.value = [
                    ...active,
                    ...next.filter(
                        (item) => item.kind === "episode" && !(item.series_id && series.has(item.series_id)),
                    ),
                ];
            });
            const saved = watchlist
                .list(0, 12, signal)
                .then((result) => {
                    if (!current()) return;
                    watchlistItems.value = result;
                    if (result.length) loading.value = false;
                })
                .catch(() => {});
            const tracked = watchlist
                .followed(0, 12, signal, { availableOnly: true })
                .then((result) => {
                    if (!current()) return;
                    followed.value = result.titles.filter((title) => title.item?.availability === "available");
                    if (followed.value.length) loading.value = false;
                })
                .catch(() => {});
            const results = await Promise.allSettled([recommendations, continuation, saved, tracked]);
            if (!current()) return;
            loaded = true;
            if (
                !background &&
                results.some((result) => result.status === "rejected") &&
                !rows.value.length &&
                !watchlistItems.value.length &&
                !followed.value.length
            )
                error.value = t("home.loadFailed");
        } finally {
            if (!signal.aborted) {
                loading.value = false;
                busy.value = false;
            }
        }
    }

    useCatalogueRefresh(() => {
        if (loaded) void loadRows(true);
    }, busy);
    onMounted(() => loadRows());
    onUnmounted(() => request?.abort());
    return { rows, followed, watchlistItems, continueWatchingItems, loading, error, loadRows };
}
