<script setup lang="ts">
defineProps<{ layout: "detail" | "person" | "file"; kind?: string }>();
</script>

<template>
  <div v-if="layout === 'file'" aria-hidden="true">
    <div class="h-64 bg-white/5 md:h-96" />
    <div class="container mx-auto -mt-56 flex flex-col gap-8 px-6 pb-8 md:flex-row">
      <div class="aspect-2/3 w-48 shrink-0 rounded-lg bg-white/10 md:w-64" />
      <div class="flex-1">
        <div class="mb-4 flex flex-col justify-between gap-5 lg:flex-row">
          <div class="h-9 w-2/3 rounded-sm bg-white/10 sm:h-10 lg:h-12" />
          <div class="h-11 w-28 rounded-sm bg-white/10" />
        </div>
        <div class="mb-5 size-11 rounded-sm bg-white/10" />
        <div class="h-6 w-1/3 rounded-sm bg-white/5" />
      </div>
    </div>
  </div>
  <div v-else-if="layout === 'person'" aria-hidden="true" class="space-y-9">
    <div class="person-intro">
      <div class="person-portrait" />
      <div class="w-full max-w-3xl space-y-3">
        <div>
          <div class="h-9 w-1/2 rounded-sm bg-white/10 sm:h-10" />
          <div class="mt-1 h-7 w-1/4 rounded-sm bg-white/5" />
        </div>
        <div class="h-5 w-2/5 rounded-sm bg-white/5" />
        <div class="space-y-3 py-1.5">
          <div v-for="i in 6" :key="i" class="h-4 rounded-sm bg-white/5 last:w-3/4" />
        </div>
        <div class="h-6 w-20 rounded-sm bg-white/10" />
      </div>
    </div>
    <div>
      <div class="shelf-heading mb-5 flex items-center">
        <div class="h-5 w-48 rounded-sm bg-white/10" />
      </div>
      <div class="flex gap-4 overflow-hidden">
        <div v-for="i in 7" :key="i" class="poster-tile aspect-2/3 rounded-sm bg-white/10" />
      </div>
    </div>
  </div>
  <div v-else aria-hidden="true" class="detail-intro">
    <div class="detail-poster self-start rounded-sm bg-white/10" :class="kind === 'episode' ? 'aspect-video' : 'aspect-2/3'" />
    <div class="min-w-0 flex-1 space-y-5">
      <div v-if="kind === 'season'" class="h-4 w-20 rounded-sm bg-white/5" />
      <div>
        <div class="h-9 w-2/3 rounded-sm bg-white/10 sm:h-10" />
        <template v-if="kind === 'episode'">
          <div class="mt-2 h-5 w-40 rounded-sm bg-white/5" />
          <div class="mt-2 h-7 w-1/2 rounded-sm bg-white/10" />
        </template>
        <div v-else-if="kind === 'movie'" class="mt-1 h-5 w-2/5 rounded-sm bg-white/5" />
      </div>
      <div class="space-y-2">
        <template v-if="kind !== 'collection'">
          <div class="h-5 w-1/2 rounded-sm bg-white/5" />
          <div class="h-5 w-40 rounded-sm bg-white/10" />
        </template>
      </div>
      <div class="flex gap-3">
        <div class="h-11 w-28 rounded-sm bg-white/10" />
        <div v-for="i in 2" :key="i" class="size-11 rounded-sm bg-white/10" />
      </div>
      <div class="max-w-3xl space-y-3 py-1.5">
        <div v-for="i in 3" :key="i" class="h-4 rounded-sm bg-white/5 last:w-3/4" />
      </div>
    </div>
  </div>
</template>
