<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from "vue";
import { type HomepageRow, items, type Library, libraries } from "@/api/client";
import MenuBar from "@/components/MenuBar.vue";

type AvailableLibrary = Library & { id: number };
const available = shallowRef<AvailableLibrary[]>([]);
const rows = shallowRef<HomepageRow[]>([]);
const loading = ref(true);
const failed = ref(false);
const controller = new AbortController();
const covers = computed(() => {
  const result = new Map<number, Set<string>>();
  for (const row of rows.value) {
    const posters = result.get(row.library_id) ?? new Set<string>();
    for (const item of row.items) {
      if (posters.size === 2) break;
      const path = "series_preview" in item && item.series_preview ? item.series_preview.poster_url : item.poster_url;
      const url = items.artworkUrl(path);
      if (url) posters.add(url);
    }
    result.set(row.library_id, posters);
  }
  return result;
});

async function loadLibraries() {
  loading.value = true;
  failed.value = false;
  try {
    available.value = (await libraries.getLibraries()).filter((library): library is AvailableLibrary => library.id != null);
  } catch {
    failed.value = true;
  } finally {
    loading.value = false;
  }
}
onMounted(() => {
  void loadLibraries();
  // Artwork is optional. Opening a library never waits for the recommendations.
  void libraries.getHomepageRows(controller.signal).then(result => { rows.value = result; }).catch(() => {});
});
onUnmounted(() => controller.abort());
</script>

<template>
  <div class="min-h-screen bg-background">
    <MenuBar :menu-libraries="available" />
    <main id="main-content" class="page-shell">
      <h1 class="page-heading mb-6">{{ $t('common.libraries') }}</h1>
      <p v-if="loading" role="status" class="text-muted">{{ $t('common.loading') }}</p>
      <div v-else-if="failed" role="alert" class="empty-state">
        <p class="mb-4">{{ $t('library.loadFailed') }}</p>
        <button type="button" class="button-secondary" @click="loadLibraries">{{ $t('common.retry') }}</button>
      </div>
      <p v-else-if="!available.length" class="empty-state">{{ $t('home.noLibraries') }}</p>
      <div v-else class="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        <RouterLink v-for="library in available" :key="library.id" :to="{ name: 'library', params: { id: library.id } }"
          class="relative flex min-h-36 flex-col justify-center gap-2 overflow-hidden rounded-[0.875rem] border bg-linear-to-r from-surface py-5 pl-5 pr-32 transition-colors hover:border-current"
          :class="library.library_type === 'movie' ? 'border-primary-200/20 to-primary-300/20 text-primary-200' : 'border-violet-300/20 to-violet-400/20 text-violet-300'">
          <span class="flex items-center gap-2 text-sm font-medium">
            <svg class="size-5" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" viewBox="0 0 24 24">
              <path v-if="library.library_type === 'movie'" d="M3 4h18v16H3zM7 4v16M17 4v16M3 9h4m10 0h4M3 15h4m10 0h4M7 12h10"/>
              <path v-else d="M2 4h20v14H2zM8 21h8"/>
            </svg>
            {{ $t(library.library_type === 'movie' ? 'reader.movies' : 'reader.series') }}
          </span>
          <span class="text-xl font-semibold wrap-anywhere text-white">{{ library.name }}</span>
          <svg v-if="!covers.get(library.id)?.size" class="absolute right-5 size-20 -rotate-6 opacity-20" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round">
            <path d="M3 4h18v16H3zM10 8l6 4-6 4z"/>
          </svg>
          <img v-for="(url, index) in covers.get(library.id)" :key="url" :src="url" alt="" loading="lazy"
            class="absolute top-1/2 h-27 w-18 -translate-y-1/2 rounded-lg object-cover shadow-lg"
            :class="index ? 'right-4 rotate-9' : 'right-11 z-10 -rotate-6'" />
        </RouterLink>
      </div>
    </main>
  </div>
</template>
