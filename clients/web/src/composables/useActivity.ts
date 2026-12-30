import { computed, onScopeDispose, type Ref, reactive, shallowRef, watch } from "vue";
import { activity, type ServerActivity, type User } from "@/api/client";

const current = shallowRef<ServerActivity>();
export const activityStatus = shallowRef<"checking" | "online" | "unavailable">("checking");
export const serverBuild = computed(() => current.value?.server_build);
export const streamRevision = computed(() => current.value?.stream_revision);
export const activeStreams = computed(() => current.value?.streams ?? []);
export const streamCount = computed(() => current.value?.stream_count ?? 0);
export const runningTasks = computed(() => current.value?.tasks ?? []);
const items = computed(() => new Set(current.value?.item_ids));
const files = computed(() => new Set(current.value?.file_ids));

// Bridge the request and the first activity snapshot, even across route changes.
const localRefreshes = reactive(new Map<number, symbol>());
export function beginMetadataRefresh(item: number) {
    const token = Symbol();
    localRefreshes.set(item, token);
    function clear() {
        if (localRefreshes.get(item) === token) localRefreshes.delete(item);
    }
    const timeout = setTimeout(clear, 60000);
    return (queued: boolean) => {
        clearTimeout(timeout);
        if (queued) setTimeout(clear, 1500);
        else clear();
    };
}

export function isAnalysing(item?: number | null, file?: number | null) {
    return (
        (item != null && (items.value.has(item) || localRefreshes.has(item))) || (file != null && files.value.has(file))
    );
}

// One connection per signed-in tab, shared by the header and every card.
export function useActivityConnection(user: Ref<User | null>) {
    watch(
        () => user?.value?.id,
        (id, _, cleanup) => {
            current.value = undefined;
            activityStatus.value = "checking";
            if (!id) return;
            let socket: WebSocket | undefined;
            let watchdog: ReturnType<typeof setTimeout>;
            let retry: ReturnType<typeof setTimeout>;
            let failures = 0;
            let nextAttempt = 0;
            let request: AbortController | undefined;
            let disposed = false;

            function stop() {
                clearTimeout(watchdog);
                clearTimeout(retry);
                request?.abort();
                const old = socket;
                socket = undefined;
                old?.close();
            }

            async function fallback() {
                if (disposed || document.hidden) return;
                const controller = new AbortController();
                request = controller;
                const timeout = setTimeout(() => controller.abort(), 8000);
                try {
                    const state = await activity.snapshot(controller.signal);
                    if (!disposed && !controller.signal.aborted) {
                        current.value = state;
                        activityStatus.value = "online";
                    }
                } catch {
                    if (!disposed && request === controller) activityStatus.value = "unavailable";
                    if (!disposed && request === controller && current.value) {
                        current.value = {
                            ...current.value,
                            stream_count: 0,
                            streams: [],
                            tasks: [],
                            file_ids: [],
                            item_ids: [],
                        };
                    }
                } finally {
                    clearTimeout(timeout);
                    if (!disposed && !document.hidden && request === controller) {
                        retry = setTimeout(() => (Date.now() >= nextAttempt ? connect() : void fallback()), 4000);
                    }
                }
            }

            function disconnected() {
                clearTimeout(watchdog);
                socket = undefined;
                nextAttempt = Date.now() + Math.min(60000, 4000 * 2 ** failures++);
                void fallback();
            }

            function connect() {
                if (disposed || document.hidden) return;
                try {
                    const channel = activity.connect();
                    socket = channel;
                    watchdog = setTimeout(() => channel.close(), 6000);
                    channel.onmessage = (event) => {
                        if (channel !== socket) return;
                        try {
                            const state: ServerActivity = JSON.parse(event.data);
                            if (
                                !Array.isArray(state.tasks) ||
                                !Array.isArray(state.item_ids) ||
                                !Array.isArray(state.file_ids)
                            ) {
                                channel.close();
                                return;
                            }
                            activityStatus.value = "online";
                            current.value = state;
                            failures = 0;
                            clearTimeout(watchdog);
                            watchdog = setTimeout(() => channel.close(), 35000);
                        } catch {
                            channel.close();
                        }
                    };
                    channel.onclose = () => {
                        if (channel === socket) disconnected();
                    };
                } catch {
                    disconnected();
                }
            }

            function visibilityChanged() {
                stop();
                request = undefined;
                if (!document.hidden) connect();
            }

            document.addEventListener("visibilitychange", visibilityChanged);
            cleanup(() => {
                disposed = true;
                localRefreshes.clear();
                stop();
                current.value = undefined;
                activityStatus.value = "checking";
                document.removeEventListener("visibilitychange", visibilityChanged);
            });
            connect();
        },
        { immediate: true },
    );
}

// Coalesce bursty updates. A full import must never launch a request per card.
export function useCatalogueRefresh(refresh: () => void, busy?: Ref<boolean>) {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let last = 0;
    function run() {
        if (busy?.value) {
            timer = setTimeout(run, 1000);
            return;
        }
        timer = undefined;
        last = Date.now();
        refresh();
    }
    let urgent = false;
    watch(current, (state, previous) => {
        if (!state || state.revision === previous?.revision) return;
        const manual = (state.manual_revision ?? 0) > (previous?.revision ?? 0);
        if (!previous && !manual) return;
        // A manual change can preempt the five-second import throttle.
        if (timer && (!manual || urgent)) return;
        clearTimeout(timer);
        urgent = manual;
        timer = setTimeout(run, manual ? 50 : Math.max(250, last + 5000 - Date.now()));
    });
    onScopeDispose(() => clearTimeout(timer));
}
export const communityRevision = computed(() => current.value?.community_revision);
