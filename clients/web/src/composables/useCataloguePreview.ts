import { computed, type InjectionKey, inject, onMounted, onUnmounted, provide, ref, shallowRef } from "vue";
import type { ItemCard, MediaCardInfo } from "@/api/client";

export type PreviewCard = ItemCard | MediaCardInfo;
const previewKey: InjectionKey<(card?: PreviewCard) => void> = Symbol("catalogue-preview");

export function previewId(card: PreviewCard) {
    return "file_name" in card ? card.item_id : card.remote || card.remote_movie_id ? null : card.id;
}

export function provideCataloguePreview(source: () => PreviewCard[]) {
    const enabled = ref(false);
    const selected = shallowRef<PreviewCard>();
    const cards = computed(source);
    let query: MediaQueryList | undefined;
    function update() {
        enabled.value = !!query?.matches;
        if (!enabled.value) selected.value = undefined;
    }
    onMounted(() => {
        query = window.matchMedia?.("(min-width: 48rem) and (hover: hover) and (pointer: fine)");
        query?.addEventListener?.("change", update);
        update();
    });
    let timer: ReturnType<typeof setTimeout>;
    onUnmounted(() => {
        clearTimeout(timer);
        query?.removeEventListener?.("change", update);
    });
    provide(previewKey, (card) => {
        if (!enabled.value) return;
        clearTimeout(timer);
        if (card)
            timer = setTimeout(() => {
                selected.value = card;
            }, 160);
    });
    return computed(() => {
        if (!enabled.value) return;
        const current = selected.value;
        if (current && cards.value.includes(current)) return current;
        const id = current && previewId(current);
        return (id && cards.value.find((card) => previewId(card) === id)) || cards.value[0];
    });
}

export function usePreviewCard(card: () => PreviewCard) {
    const select = inject(previewKey, null);
    if (!select) return {};
    return {
        onPointerenter: (event: PointerEvent) => {
            if (event.pointerType !== "touch") select(card());
        },
        onPointerleave: () => select(),
        onFocusin: () => select(card()),
    };
}
