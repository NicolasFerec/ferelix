<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";

const props = defineProps<{ address: string }>();
const { t } = useI18n();
const text = ref<HTMLElement>();
const result = ref<"copied" | "manual">();

async function copy() {
    try {
        await navigator.clipboard.writeText(props.address);
        result.value = "copied";
    } catch {
        // Local HTTP installations may not have access to the Clipboard API.
        if (!text.value) return;
        const selection = window.getSelection();
        selection?.selectAllChildren(text.value);
        result.value = "manual";
        try {
            if (selection?.toString() === props.address && document.execCommand?.("copy")) {
                result.value = "copied";
                selection.removeAllRanges();
            }
        } catch {
            // Leave the address selected for manual copying.
        }
    }
}
</script>

<template>
    <div class="flex flex-wrap items-center gap-3">
        <code ref="text" class="min-w-0 flex-1 basis-52 select-all break-all text-base text-primary-300">{{ address }}</code>
        <button type="button" class="button-secondary" @click="copy">{{ t("remote.serverAddress.copy") }}</button>
    </div>
    <p aria-live="polite" :class="result === 'copied' ? 'text-emerald-300' : 'text-amber-300'">
        {{ result ? t(`remote.serverAddress.${result}`) : "" }}
    </p>
</template>
