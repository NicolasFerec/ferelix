<script setup lang="ts">
import type { SeriesStatus } from "@/api/client";

defineProps<{ status?: SeriesStatus | null }>();
</script>

<template>
  <span v-if="status" class="series-status poster-banner text-white">
    {{ $t(`items.seriesStatus.${status}`) }}
  </span>
</template>
