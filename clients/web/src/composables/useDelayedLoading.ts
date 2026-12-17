import { type Ref, shallowRef, watch } from "vue";

// Keep an existing list mounted for fast responses. Never delay actual results.
export function useDelayedLoading(pending: Ref<boolean>, hasContent: () => boolean) {
    const visible = shallowRef(false);
    watch(
        pending,
        (busy, _, cleanup) => {
            visible.value = busy && !hasContent();
            if (!busy || visible.value) return;
            const timer = setTimeout(() => {
                visible.value = true;
            }, 120);
            cleanup(() => clearTimeout(timer));
        },
        { immediate: true },
    );
    return visible;
}
