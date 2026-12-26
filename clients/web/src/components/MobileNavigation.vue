<script setup lang="ts">
import { useRoute } from "vue-router";

defineProps<{ arrivals: number }>();
const route = useRoute();
const tabs = [
  { name: "home", label: "common.homepage", icon: "M3 10 12 3l9 7v11h-6v-7H9v7H3Z" },
  { name: "libraries", label: "library.title", icon: "M4 3v18M9 3v18M14 3v18M17 4l4 16" },
  { name: "watchlist", label: "watchlist.title", icon: "M5 3h14v18l-7-5-7 5Z" },
  { name: "search", label: "discovery.title", icon: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6" },
] as const;
</script>

<template>
  <nav id="mobile-navigation" :aria-label="$t('common.menu')"
    class="fixed inset-x-0 bottom-0 z-40 grid grid-cols-4 border-t border-outline bg-background pb-[env(safe-area-inset-bottom)] md:hidden">
    <RouterLink v-for="tab in tabs" :key="tab.name" :to="{ name: tab.name }"
      :aria-current="route.name === tab.name ? 'page' : route.name === 'library' && tab.name === 'libraries' ? 'location' : undefined"
      class="flex h-16 flex-col items-center justify-center gap-1 text-[clamp(0.6875rem,3.2vw,0.8125rem)] font-medium text-muted transition-colors aria-[current]:text-primary-200 focus-visible:outline-offset-[-3px]">
      <span class="relative">
        <svg class="size-6" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path :d="tab.icon" /></svg>
        <span v-if="tab.name === 'watchlist' && arrivals" role="status" :aria-label="$t('watchlist.arrivals', arrivals)"
          class="absolute -top-1 left-4 min-w-4 rounded-full bg-primary-600 px-1 text-center text-[10px] leading-4 text-white">{{ arrivals }}</span>
      </span>
      {{ $t(tab.label) }}
    </RouterLink>
  </nav>
</template>
