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

// One tab-local preview, scoped to the authenticated session. A reload (including
// after a server restart) can paint it while all five requests revalidate.
const cacheKey = "ferelix.home.v1";
type Preview = {
    session: string;
    expires: number;
    rows: HomepageRow[];
    followed: FollowedCard[];
    saved: MediaCardInfo[];
    resume: ItemCard[];
};

function restore(session?: string) {
    try {
        const value: Preview | null = JSON.parse(sessionStorage.getItem(cacheKey) ?? "null");
        if (
            session &&
            value?.session === session &&
            value.expires > Date.now() &&
            [value.rows, value.followed, value.saved, value.resume].every(Array.isArray)
        )
            return value;
        sessionStorage.removeItem(cacheKey);
    } catch {
        // Storage may be disabled or a previous entry unreadable.
    }
}

export function useHomeRows() {
    const { t } = useI18n();
    const session = account()?.session_id;
    const preview = restore(session);
    const rows = shallowRef<HomepageRow[]>(preview?.rows ?? []);
    const followed = shallowRef<FollowedCard[]>(preview?.followed ?? []);
    const watchlistItems = shallowRef<MediaCardInfo[]>(preview?.saved ?? []);
    const continueWatchingItems = shallowRef<ItemCard[]>(preview?.resume ?? []);
    const busy = ref(false);
    const loading = ref(!preview);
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
        loading.value = !loaded && !preview;
        error.value = "";
        try {
            // Start the top shelves first. A lower shelf must never paint before
            // we know whether the shelves above it exist.
            const resume = items.resume(24, signal).then((active) => {
                if (current() && !preview && !loaded && active.length) continueWatchingItems.value = active;
                return active;
            });
            const personal = Promise.allSettled([
                resume,
                items.nextUp(24, signal, true),
                watchlist.list(0, 12, signal),
                watchlist.followed(0, 12, signal, { availableOnly: true }),
            ]).then(([active, next, saved, tracked]) => {
                if (!current()) return false;
                if (active.status === "fulfilled") {
                    const series = new Set(active.value.flatMap((item) => (item.series_id ? [item.series_id] : [])));
                    const upcoming = next.status === "fulfilled" ? next.value : [];
                    continueWatchingItems.value = [
                        ...active.value,
                        ...upcoming.filter(
                            (item) => item.kind === "episode" && !(item.series_id && series.has(item.series_id)),
                        ),
                    ];
                }
                if (saved.status === "fulfilled") watchlistItems.value = saved.value;
                if (tracked.status === "fulfilled")
                    followed.value = tracked.value.titles.filter((title) => title.item?.availability === "available");
                return [active, next, saved, tracked].every((result) => result.status === "fulfilled");
            });
            const [personalResult, recommendations] = await Promise.allSettled([
                personal,
                libraries.getHomepageRows(signal, seed),
            ]);
            if (!current()) return;
            loaded = true;
            if (recommendations.status === "fulfilled")
                rows.value = recommendations.value.filter((row) => row.items.length);
            const complete =
                personalResult.status === "fulfilled" && personalResult.value && recommendations.status === "fulfilled";
            if (complete && session) {
                const snapshot: Preview = {
                    session,
                    expires: Date.now() + 30 * 60_000,
                    rows: rows.value.filter((row) => row.shuffle_seed == null),
                    followed: followed.value,
                    saved: watchlistItems.value,
                    resume: continueWatchingItems.value,
                };
                try {
                    sessionStorage.setItem(cacheKey, JSON.stringify(snapshot));
                } catch {
                    // A storage quota should never block live results.
                }
            }
            if (
                !complete &&
                !background &&
                !rows.value.length &&
                !watchlistItems.value.length &&
                !followed.value.length &&
                !continueWatchingItems.value.length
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
