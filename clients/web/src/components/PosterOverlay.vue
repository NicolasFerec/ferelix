<script setup lang="ts">
import type { RouteLocationRaw } from "vue-router";

defineProps<{ label: string; to?: RouteLocationRaw | null; pending?: boolean; fullPoster?: boolean }>();
const emit = defineEmits<{ continue: [] }>();
</script>

<template>
  <div class="pointer-events-none absolute inset-0 grid place-items-center opacity-0 motion-safe:transition-opacity group-hover/poster:bg-black/25 group-hover/poster:opacity-100 focus-within:bg-black/25 focus-within:opacity-100 [@media(hover:none)]:opacity-100">
    <component :is="to ? 'RouterLink' : 'button'"
      v-bind="to ? { to } : { type: 'button', disabled: pending }"
      :aria-label="label" :aria-busy="pending || undefined"
      :class="{ 'after:absolute after:inset-0': fullPoster }"
      class="pointer-events-auto flex size-11 cursor-pointer items-center justify-center rounded-full border-2 border-transparent bg-white/95 text-background shadow-lg motion-safe:transition-colors hover:border-primary-400 hover:bg-black/85 hover:text-primary-300 focus-visible:border-primary-400 focus-visible:bg-black/85 focus-visible:text-primary-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white disabled:cursor-wait"
      @click="!to && emit('continue')">
      <svg aria-hidden="true" class="size-6" viewBox="0 0 24 24" fill="currentColor"><path d="M9 5v14l11-7z" /></svg>
    </component>
  </div>
</template>
