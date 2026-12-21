import { onUnmounted, readonly, ref } from "vue";

// Only preview the target in the controls. Heartbeats still use the real media clock.
export function useSeekBurst(commit: (seconds: number) => void) {
    const target = ref<number | null>(null);
    let origin = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;

    function cancel() {
        clearTimeout(timer);
        target.value = null;
    }

    function step(position: number, duration: number, delta: number) {
        if (target.value === null) origin = position;
        const next = Math.max(0, Math.min(duration, (target.value ?? origin) + delta));
        cancel();
        if (next !== origin) {
            target.value = next;
            timer = setTimeout(() => {
                target.value = null;
                commit(next);
            }, 250);
        }
        return next - origin;
    }

    onUnmounted(cancel);
    return { target: readonly(target), step, cancel };
}
