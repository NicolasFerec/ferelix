<script setup lang="ts">
import DetailSkeleton from "./DetailSkeleton.vue";

defineProps<{
  layout?: "grid" | "detail" | "file" | "person" | "rows" | "tracks" | "favorites";
  kind?: string;
  heading?: boolean;
  caption?: boolean;
  rowHeight?: number;
  count?: number;
}>();
</script>

<template>
  <div role="status" class="motion-safe:animate-pulse"
    :class="{ 'max-h-dvh overflow-hidden': !rowHeight && (!layout || layout === 'grid') }"
    :aria-label="$t('common.loading')">
    <DetailSkeleton v-if="layout === 'detail' || layout === 'file' || layout === 'person'" :layout="layout" :kind="kind" />
    <div v-else-if="layout === 'tracks'" class="max-w-2xl space-y-2" aria-hidden="true">
      <div v-for="i in 3" :key="i" class="flex h-[calc(1.5rem+2px)] items-center gap-3">
        <div class="h-3 w-24 rounded-sm bg-white/10" />
        <div class="h-3 rounded-sm bg-white/5" :class="['w-1/3', 'w-2/5', 'w-1/6'][i-1]" />
      </div>
    </div>
    <template v-else>
      <div v-for="row in layout === 'rows' ? 2 : 1" :key="row" aria-hidden="true" :class="{ 'mb-5': layout === 'rows' }">
        <div v-if="layout === 'rows' || heading" class="flex h-7 items-center" :class="layout === 'rows' ? 'shelf-heading mb-2.5' : 'mb-4'">
          <div class="h-5 w-48 rounded-sm bg-white/10" />
        </div>
        <div :class="layout === 'rows' ? 'shelf-strip -mx-1 px-1 overflow-hidden' : layout === 'favorites' ? 'flex gap-(--poster-gap) overflow-hidden pb-2' : ['grid poster-grid', { 'episode-grid': kind === 'episode' }]"
          :style="rowHeight ? { gridAutoRows: rowHeight + 'px' } : undefined">
          <div v-for="i in count ?? (layout === 'rows' || layout === 'favorites' ? 7 : 21)" :key="i"
            :class="{ 'poster-tile': layout === 'rows' || layout === 'favorites' }">
            <div class="rounded-sm bg-white/10" :class="kind === 'episode' ? 'aspect-video' : 'aspect-2/3'" />
            <div class="flex h-5 items-center" :class="layout === 'favorites' ? 'mt-2' : 'mt-3'">
              <div class="h-3.5 w-4/5 rounded-sm bg-white/10" />
            </div>
            <div class="flex h-4 items-center" :class="{ 'mt-1': layout !== 'favorites' }">
              <div class="h-3 w-1/2 rounded-sm bg-white/5" />
            </div>
            <div v-if="caption || kind === 'episode'" class="mt-1 flex h-4 items-center">
              <div class="h-3 w-1/3 rounded-sm bg-white/5" />
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
