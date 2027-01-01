<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { items } from "../api/client";
import type { Schema } from "./media";
import { restore } from "./navigation";
import Panel from "./Panel.vue";

const props = defineProps<{ container?: number; ids: number[] }>();
const emit = defineEmits<{ refresh: []; close: [] }>();
const { t } = useI18n();
const preview = ref<Schema["BulkWatchStateResponse"]>(),
    busy = ref(false),
    error = ref(""),
    watched = ref(false);
async function run(value: boolean) {
    if (busy.value) return;
    busy.value = true;
    error.value = "";
    watched.value = value;
    try {
        const result = props.container
            ? await items.bulkWatched(props.container, value, preview.value?.revision_token)
            : await items.watchSelection(props.ids, value, preview.value?.revision_token);
        if (result.applied) emit("refresh");
        else preview.value = result;
    } catch (e) {
        preview.value = undefined;
        error.value = (e as { status?: number }).status === 409 ? "web.selection.conflict" : "error";
    } finally {
        busy.value = false;
        void restore();
    }
}
</script>
<template>
    <Panel @close="emit('close')">
        <h2>{{ t("items.watchActions") }}</h2>
        <p v-if="error" class="error">{{ t(error) }}</p>
        <template v-if="preview"
            ><p>{{ t(watched ? "items.bulkWatched" : "items.bulkUnwatched", { count: preview.count }) }}</p>
            <button type="button" :disabled="busy || !preview.count" @click="run(watched)">
                {{ t("common.confirm") }}
            </button></template
        >
        <template v-else
            ><button type="button" :disabled="busy" @click="run(true)">{{ t("items.markWatched") }}</button>
            <button type="button" :disabled="busy" @click="run(false)">
                {{ t("items.markUnwatched") }}
            </button></template
        >
    </Panel>
</template>
