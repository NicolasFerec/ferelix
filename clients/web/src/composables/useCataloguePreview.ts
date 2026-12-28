import { computed, type InjectionKey, inject, onUnmounted, provide, shallowRef, watch } from "vue";
import type { ItemCard, MediaCardInfo } from "@/api/client";
import { useDesktopCatalogue } from "./useDesktopCatalogue";

export type PreviewCard = ItemCard | MediaCardInfo;
const previewKey: InjectionKey<(card?: PreviewCard) => void> = Symbol("catalogue-preview");

export function previewId(card: PreviewCard) {
    return "file_name" in card ? card.item_id : card.remote || card.remote_movie_id ? null : card.id;
}

export function provideCataloguePreview(source: () => PreviewCard[]) {
    const enabled = useDesktopCatalogue();
    const selected = shallowRef<PreviewCard>();
    const cards = computed(source);
    let timer: ReturnType<typeof setTimeout>;
    watch(enabled, () => {
        clearTimeout(timer);
        selected.value = undefined;
    });
    onUnmounted(() => clearTimeout(timer));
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
