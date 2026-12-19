<script setup lang="ts">
import { isAnalysing } from "@/composables/useActivity";

defineProps<{ itemId?: number | null; fileId?: number | null }>();
</script>

<template>
  <span v-if="isAnalysing(itemId, fileId)" role="status" :title="$t('activity.analysing')"
    class="pointer-events-none absolute z-10 bottom-3 left-2 grid size-8 place-items-center rounded-full bg-black/80 text-primary-300 shadow-lg">
    <span aria-hidden="true" class="size-4 rounded-full border-2 border-current border-r-transparent motion-safe:animate-spin" />
    <span class="sr-only">{{ $t('activity.analysing') }}</span>
  </span>
</template>
