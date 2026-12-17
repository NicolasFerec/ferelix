<script setup lang="ts">
defineProps<{ layout?: "grid" | "detail" | "rows" | "lines" }>();
</script>

<template>
  <div role="status" class="motion-safe:animate-pulse" :aria-label="$t('common.loading')">
    <div v-if="layout === 'detail' || layout === 'lines'" class="flex flex-col gap-8 md:flex-row" aria-hidden="true">
      <div v-if="layout === 'detail'" class="aspect-2/3 w-40 shrink-0 self-start rounded-sm bg-white/10 sm:w-48 md:w-56" />
      <div class="w-full max-w-2xl space-y-5 py-3">
        <div class="h-9 w-2/3 rounded-sm bg-white/10" />
        <div class="h-4 w-1/3 rounded-sm bg-white/5" />
        <div class="h-11 w-36 rounded-sm bg-white/10" />
        <div v-for="i in 3" :key="i" class="h-4 rounded-sm bg-white/5 last:w-3/4" />
      </div>
    </div>
    <template v-else>
      <div v-for="row in layout === 'rows' ? 2 : 1" :key="row" aria-hidden="true" class="mb-8">
        <div v-if="layout === 'rows'" class="mb-4 h-6 w-48 rounded-sm bg-white/10" />
        <div class="grid poster-grid overflow-hidden" :class="{ 'grid-rows-1 auto-rows-[0] gap-y-0!': layout === 'rows' }">
          <div v-for="i in layout === 'rows' ? 7 : 14" :key="i" class="overflow-hidden">
            <div class="aspect-2/3 rounded-sm bg-white/10" />
            <div class="mt-3 h-5 w-4/5 rounded-sm bg-white/10" />
            <div class="mt-1 h-4 w-1/3 rounded-sm bg-white/5" />
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
