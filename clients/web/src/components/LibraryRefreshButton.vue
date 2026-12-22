<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { libraries } from "@/api/client";
import { useToast } from "@/composables/useToast";

const props = defineProps<{ libraryId: number }>();
const emit = defineEmits<{ dismiss: [] }>();
const toast = useToast();
const { t } = useI18n();

async function refresh() {
    emit("dismiss");
    try {
        const queued = await libraries.refreshMetadata(props.libraryId);
        toast.primary(t(queued ? "libraries.refreshStarted" : "libraries.noRefresh"));
    } catch {
        toast.error(t("libraries.refreshFailed"));
    }
}
</script>

<template>
    <button type="button" @click="refresh">{{ t("metadata.refresh") }}</button>
</template>
