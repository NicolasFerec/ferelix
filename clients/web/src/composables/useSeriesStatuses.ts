import { type InjectionKey, inject, type ObjectDirective, onBeforeUnmount, provide, reactive } from "vue";
import { type FollowedCard, type PersonDetail, reader, type SeriesStatus } from "@/api/client";

type Work = PersonDetail["works"][number] | FollowedCard;
const statusKey: InjectionKey<ReturnType<typeof useSeriesStatuses>> = Symbol("seriesStatuses");

export function provideSeriesStatuses() {
    provide(statusKey, useSeriesStatuses());
}

export function useSharedSeriesStatuses() {
    return inject(statusKey, useSeriesStatuses, true);
}

function knownStatus(work?: Work) {
    return work && "series_status" in work ? work.series_status : undefined;
}

export function useSeriesStatuses() {
    const statuses = reactive(new Map<number, SeriesStatus>());
    const pending = new Set<number>();
    const requested = new Set<number>();
    const targets = new WeakMap<Element, number>();
    const controller = new AbortController();
    let loading = false;

    async function drain() {
        if (loading) return;
        loading = true;
        try {
            while (pending.size && !controller.signal.aborted) {
                const ids = [...pending].slice(0, 8);
                for (const id of ids) pending.delete(id);
                const result = await reader.seriesStatuses(ids, controller.signal);
                for (const [id, status] of Object.entries(result)) statuses.set(Number(id), status);
            }
        } catch {
            // Status is optional. Leave the posters usable when discovery fails.
        } finally {
            loading = false;
        }
    }

    const observer =
        typeof IntersectionObserver === "undefined"
            ? undefined
            : new IntersectionObserver(
                  (entries) => {
                      for (const entry of entries) {
                          if (!entry.isIntersecting) continue;
                          observer?.unobserve(entry.target);
                          const id = targets.get(entry.target);
                          if (!id || requested.has(id)) continue;
                          requested.add(id);
                          pending.add(id);
                      }
                      void drain();
                  },
                  { rootMargin: "200px" },
              );

    function remoteId(work?: Work) {
        if (!work) return undefined;
        if ("tmdb_id" in work) return work.kind === "series" ? work.tmdb_id : undefined;
        return work.key.startsWith("tmdb:series:") ? Number(work.key.split(":")[2]) : undefined;
    }

    const vObserveSeries: ObjectDirective<HTMLElement, Work | undefined> = {
        mounted(el, { value }) {
            const id = remoteId(value);
            if (!id || knownStatus(value) || requested.has(id)) return;
            targets.set(el, id);
            observer?.observe(el);
        },
        unmounted(el) {
            observer?.unobserve(el);
            targets.delete(el);
        },
    };

    onBeforeUnmount(() => {
        observer?.disconnect();
        controller.abort();
    });

    function statusFor(work?: Work) {
        return knownStatus(work) ?? statuses.get(remoteId(work) ?? 0);
    }
    return { statusFor, vObserveSeries };
}
