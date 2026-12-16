import { computed, onScopeDispose, type Ref, shallowRef, watch } from "vue";
import { activity, type ServerActivity, type User } from "@/api/client";

const current = shallowRef<ServerActivity>();
export const runningTasks = computed(() => current.value?.tasks ?? []);
const items = computed(() => new Set(current.value?.item_ids));
const files = computed(() => new Set(current.value?.file_ids));

export function isAnalysing(item?: number | null, file?: number | null) {
    return (item != null && items.value.has(item)) || (file != null && files.value.has(file));
}

// One connection per signed-in tab, shared by the header and every card.
export function useActivityConnection(user: Ref<User | null>) {
    watch(
        () => user?.value?.id,
        (id, _, cleanup) => {
            current.value = undefined;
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
                    if (!controller.signal.aborted) current.value = state;
                } catch {
                    if (!disposed && request === controller && current.value) {
                        current.value = { tasks: [], file_ids: [], item_ids: [], revision: current.value.revision };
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
                stop();
                current.value = undefined;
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
    watch(
        () => current.value?.revision,
        (revision, previous) => {
            if (previous == null || revision == null || timer) return;
            timer = setTimeout(run, Math.max(250, last + 5000 - Date.now()));
        },
    );
    onScopeDispose(() => clearTimeout(timer));
}
