<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { focus, keyName, move, restore } from "./navigation";

const emit = defineEmits<{ close: [] }>();
const { t } = useI18n();
const panel = ref<HTMLDialogElement>();
const previous = document.activeElement as HTMLElement;
function intercept(e: KeyboardEvent) {
    const k = keyName(e);
    e.stopImmediatePropagation();
    if (e.target instanceof HTMLInputElement) {
        if (
            k === "Backspace" ||
            (k === "ArrowLeft" && e.target.selectionStart !== 0) ||
            (k === "ArrowRight" && e.target.selectionEnd !== e.target.value.length)
        )
            return;
    }
    if (e.target instanceof HTMLSelectElement && k === "Enter") return;
    if (["Escape", "Backspace", "Cancel"].includes(k)) {
        e.preventDefault();
        emit("close");
    } else if (k.startsWith("Arrow")) {
        e.preventDefault();
        if (!move(k) && panel.value)
            panel.value.scrollTop += k === "ArrowDown" ? 220 : k === "ArrowUp" ? -220 : 0;
    } else if (k === "Done" || (k === "Enter" && e.target instanceof HTMLInputElement)) {
        e.preventDefault();
        move("ArrowDown");
    }
}
onMounted(() => {
    panel.value?.showModal();
    window.addEventListener("keydown", intercept, true);
    void restore();
});
onUnmounted(() => {
    window.removeEventListener("keydown", intercept, true);
    void nextTick(() => {
        if (previous?.isConnected) focus(previous);
    });
});
</script>
<template>
    <dialog ref="panel" @cancel.prevent="emit('close')">
        <button type="button" class="dismiss" @click="emit('close')">← {{ t("back") }}</button><slot />
    </dialog>
</template>
