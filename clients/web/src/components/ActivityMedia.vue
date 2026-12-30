<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { components } from "@/api/types";

const props = defineProps<{ target: components["schemas"]["AnalysisTarget"]; seasonOnly?: boolean }>();
const emit = defineEmits<{ navigate: [] }>();
const { t } = useI18n();
const destination = computed(() => {
    const { item_id, season_id } = props.target;
    if (!item_id) return;
    if (!props.seasonOnly || !season_id) return `/items/${item_id}`;
    return `/items/${item_id}?season=${season_id === item_id ? "direct" : season_id}`;
});
</script>

<template>
    <component
        :is="destination ? 'RouterLink' : 'span'"
        :to="destination"
        class="block min-w-0 rounded-sm text-pretty text-sm [overflow-wrap:anywhere]"
        :class="destination && 'hover:underline focus-visible:outline-2 focus-visible:outline-primary-400'"
        @click="destination && emit('navigate')"
    >
        <span class="font-medium text-white">{{ target.title }}</span>
        <span v-if="target.season != null" class="text-muted"> · {{ t("activity.season", { number: target.season }) }}</span>
        <span v-if="!seasonOnly && target.episodes.length" class="text-muted"> · {{ t("activity.episode", { number: target.episodes[0] }) }}</span>
    </component>
</template>
