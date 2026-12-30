<script setup lang="ts">
import { nextTick } from "vue";
import { useFloatingDropdown } from "@/composables/useFloatingDropdown";
import AdminIcon from "./AdminIcon.vue";

defineProps<{ label: string }>();
const { isOpen, triggerRef, menuRef, menuStyle, toggle, close } = useFloatingDropdown();
async function show() {
    toggle();
    await nextTick();
    menuRef.value?.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus({ preventScroll: true });
}
function dismiss() {
    close();
    triggerRef.value?.focus({ preventScroll: true });
}
</script>
<template>
    <button
        ref="triggerRef"
        type="button"
        class="button-icon relative"
        :aria-label="label"
        :title="label"
        :aria-expanded="isOpen"
        @click="show"
    >
        <AdminIcon name="more" class="size-5" />
    </button>
    <Teleport to="body">
        <fieldset
            :aria-label="label"
            v-if="isOpen"
            ref="menuRef"
            :style="menuStyle"
            class="fixed z-80 min-w-44 overflow-auto rounded-lg border border-outline bg-surface-raised p-1 text-sm shadow-xl"
            @keydown.esc.stop="dismiss"
            @click="dismiss"
            @focusout="$event.relatedTarget && $event.relatedTarget !== triggerRef && !menuRef?.contains($event.relatedTarget as Node) && close()"
        >
            <slot />
        </fieldset>
    </Teleport>
</template>
<style scoped>
fieldset :deep(button) {
    display: flex;
    width: 100%;
    padding: 9px 12px;
    border-radius: var(--ui-radius);
    cursor: pointer;
}
fieldset :deep(button:hover) {
    background: #ffffff0d;
}
</style>
