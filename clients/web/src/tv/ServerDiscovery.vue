<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import type { LocalServer } from "../services/lanDiscovery";
import { runtime } from "./runtime";

defineProps<{ busy: boolean }>();
const emit = defineEmits<{ select: [url: string] }>();
const { t } = useI18n();
const results = ref<LocalServer[]>([]);
const state = ref<"searching" | "empty" | "found" | "unsupported">("searching");
let current: AbortController | undefined;
async function search() {
    if (!runtime.discover) return;
    current?.abort();
    const controller = new AbortController();
    current = controller;
    results.value = [];
    state.value = "searching";
    const available = await runtime
        .discover(controller.signal, (entry) => {
            if (
                controller.signal.aborted ||
                results.value.length >= 12 ||
                results.value.some((s) => s.url === entry.url)
            )
                return;
            results.value.push(entry);
        })
        .catch(() => false);
    if (!controller.signal.aborted)
        state.value = results.value.length ? "found" : available ? "empty" : "unsupported";
}
onMounted(search);
onBeforeUnmount(() => current?.abort());
</script>
<template>
    <div v-if="state !== 'unsupported'" class="lan">
        <p role="status">
            {{ t(results.length ? "lanFound" : state === "searching" ? "lanSearching" : "lanEmpty") }}
        </p>
        <button
            type="button"
            v-for="entry in results"
            :key="entry.url"
            :disabled="busy"
            @click="emit('select', entry.url)"
        >
            {{ entry.name }} <small>{{ entry.url }}</small>
        </button>
        <button
            type="button"
            :disabled="busy"
            :aria-disabled="state === 'searching'"
            @click="state !== 'searching' && search()"
        >
            {{ t("lanRetry") }}
        </button>
    </div>
</template>
