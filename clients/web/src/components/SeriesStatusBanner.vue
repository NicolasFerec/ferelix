<script setup lang="ts">
import type { SeriesStatus } from "@/api/client";

defineProps<{ status?: SeriesStatus | null }>();
</script>

<template>
  <span v-if="status" class="series-status pointer-events-none absolute inset-x-0 top-0 bg-black/75 px-2 py-2 text-center text-xs font-semibold tracking-wider text-white uppercase">
    {{ $t(`items.seriesStatus.${status}`) }}
  </span>
</template>
