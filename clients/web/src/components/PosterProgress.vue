<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{ percent: number }>();
const progress = computed(() => Math.min(100, Math.max(0, props.percent || 0)));
</script>

<template>
  <div v-if="progress > 0" role="progressbar" :aria-label="$t('mediaDetail.progress')"
    :aria-valuenow="Math.round(progress)" :aria-valuemin="0" :aria-valuemax="100"
    class="pointer-events-none absolute inset-x-0 bottom-0 h-progress bg-black/60">
    <div class="h-full min-w-0.5 bg-primary-500" :style="{ width: `${progress}%` }"></div>
  </div>
</template>
