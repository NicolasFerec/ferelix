import { onUnmounted, ref } from "vue";

// Keep touch layouts on tablets and on phones in landscape.
export function useDesktopCatalogue() {
    const media = window.matchMedia?.("(min-width: 48rem) and (hover: hover) and (pointer: fine)");
    const desktop = ref(!!media?.matches);
    const update = () => {
        desktop.value = !!media?.matches;
    };
    media?.addEventListener?.("change", update);
    onUnmounted(() => media?.removeEventListener?.("change", update));
    return desktop;
}
