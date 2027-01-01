<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import { type FollowedCard, type ItemCard, type MediaCardInfo, type SavedCard, type WatchlistSort, watchlist } from "@/api/client";
import CatalogueSort from "@/components/CatalogueSort.vue";
import FollowedTitleCard from "@/components/FollowedTitleCard.vue";
import LoadingSkeleton from "@/components/LoadingSkeleton.vue";
import MediaList from "@/components/MediaList.vue";
import MenuBar from "@/components/MenuBar.vue";
import SearchResults from "@/components/SearchResults.vue";
import { useCatalogueRefresh } from "@/composables/useActivity";
import { sorts } from "@/composables/useCatalogueFilters";
import { useDelayedLoading } from "@/composables/useDelayedLoading";
import { provideSeriesStatuses } from "@/composables/useSeriesStatuses";
import {loadSaved} from "@/services/cataloguePages";
import { formatReleaseDate } from "@/services/mediaDisplay";

provideSeriesStatuses();
const route = useRoute();
const router = useRouter();
const { t, locale } = useI18n();
const isSearch = computed(() => route.name === "search");
const query = computed(() => typeof route.query.q === "string" ? route.query.q.trim().slice(0, 200) : "");
const page = computed(() => Math.max(1, Math.min(1000000, Math.floor(Number(route.query.page) || 1))));
const heading = computed(() => {
  if (!isSearch.value) return t("watchlist.title");
  return query.value ? t("discovery.resultsFor", { query: query.value }) : t("discovery.title");
});
const options = sorts.filter(option => ["added", "release", "title"].includes(option.forward));
const sort = computed<WatchlistSort>(() => {
  const value = route.query.sort;
  return options.some(option => value === option.forward || value === option.reverse) ? value as WatchlistSort : "added";
});
function changeSort(value: string) {
  void router.replace({ query: { sort: value } });
}
const available = ref<SavedCard[]>([]);
const unavailable = ref<SavedCard[]>([]);
const pendingTitles = computed(() => unavailable.value.flatMap(row =>
  "tmdb_id" in row.card ? [{ row, title: row.card }] : []
));
type Playable = { row: SavedCard; item: MediaCardInfo | ItemCard; followed: FollowedCard | null };
const playable = computed(() => available.value.flatMap<Playable>(row => {
  const card = row.card;
  if ("file_name" in card) return [{ row, item: card, followed: null }];
  return card.item ? [{ row, item: card.item, followed: card }] : [];
}));
function caption(row: SavedCard) {
  if (sort.value.startsWith("added")) {
    return new Date(row.added_at + "Z").toLocaleDateString(locale.value, { dateStyle: "medium" });
  }
  if (sort.value.startsWith("release") && row.release_date) return formatReleaseDate(row.release_date, locale.value);
  return "";
}
const fetching = ref(false);
const showSkeleton = useDelayedLoading(fetching, () => !!(available.value.length || unavailable.value.length));
const requestBusy = ref(false);
const error = ref("");
const hasNext = ref(false);
const revision = ref(0);
function destination(targetPage: number) {
  return { query: { sort: sort.value, page: String(targetPage) } };
}
const live = ref(0);
useCatalogueRefresh(() => { if (!isSearch.value && !error.value) live.value++; }, requestBusy);
watch(() => [route.name, query.value, page.value, revision.value, sort.value, live.value], async (next, previous, onCleanup) => {
  const background = previous && next[5] !== previous[5] && next.slice(0,5).every((v,i)=>v===previous[i]);
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  error.value = "";
  if (isSearch.value) {
    available.value = [];
    unavailable.value = [];
    requestBusy.value = false;
    fetching.value = false;
    hasNext.value = false;
    return;
  }
  if (!background) hasNext.value = false;
  requestBusy.value = true;
  fetching.value = !background;
  try {
    const result=await loadSaved(page.value-1,sort.value,controller.signal);
    controller.signal.throwIfAborted();
    available.value = result.available;
    unavailable.value = result.unavailable;
    hasNext.value = result.has_more;
    if (!result.available.length && !result.unavailable.length && page.value > 1 && revision.value) {
      void router.replace(destination(page.value - 1));
    }
  } catch {
    if (!background && !controller.signal.aborted) error.value = t("watchlist.loadFailed");
  } finally {
    if (!controller.signal.aborted) { fetching.value = false; requestBusy.value = false; }
  }
}, { immediate: true });
</script>

<template>
  <div class="min-h-screen bg-background">
    <MenuBar />
    <main id="main-content" class="page-shell">
      <h1 class="page-heading wrap-anywhere" :class="isSearch ? 'mb-8' : 'mb-3'" aria-live="polite">{{ heading }}</h1>
      <div v-if="!isSearch" class="mb-8 flex flex-wrap items-center justify-between gap-4">
        <p class="max-w-2xl text-sm leading-6 text-muted">{{ $t('watchlist.description') }}</p>
        <CatalogueSort :options="options" :model-value="sort" @update:model-value="changeSort" />
      </div>
      <SearchResults v-if="isSearch && query" :key="JSON.stringify([query, locale, page])" :query="query" :language="locale" :page="page" />
      <LoadingSkeleton v-if="showSkeleton" heading :caption="!sort.startsWith('title')" />
      <div v-else-if="error" role="alert" class="empty-state"><p class="mb-5 text-red-200">{{ error }}</p><button type="button" class="button-secondary" @click="revision++">{{ $t('common.retry') }}</button></div>
      <div v-else-if="isSearch && !query" class="empty-state"><p>{{ $t('discovery.fullPlaceholder') }}</p></div>
      <template v-else-if="!isSearch">
        <section :inert="fetching" v-if="playable.length" aria-labelledby="watchlist-available" class="mb-9">
          <h2 id="watchlist-available" class="mb-4 text-xl font-semibold tracking-tight">{{ $t('watchlist.available') }}</h2>
          <div class="grid poster-grid">
            <MediaList :items="playable.map(entry => entry.item)" @changed="revision++">
              <template #editorial="{ index }">
                <FollowedTitleCard v-if="playable[index].followed" :title="playable[index].followed!" @changed="revision++" />
              </template>
              <template #caption="{ index }">
                <p v-if="caption(playable[index].row)" class="mt-1 text-xs text-muted">{{ caption(playable[index].row) }}</p>
              </template>
            </MediaList>
          </div>
        </section>
        <section :inert="fetching" v-if="unavailable.length" aria-labelledby="watchlist-unavailable">
          <h2 id="watchlist-unavailable" class="mb-4 text-xl font-semibold tracking-tight">{{ $t('watchlist.unavailable') }}</h2>
          <div class="grid poster-grid">
            <div v-for="{ row, title } in pendingTitles" :key="title.kind + title.tmdb_id" class="min-w-0">
              <FollowedTitleCard :title="title" @changed="revision++" />
              <p v-if="caption(row)" class="mt-1 text-xs text-muted">{{ caption(row) }}</p>
            </div>
          </div>
        </section>
        <div v-if="!available.length && !unavailable.length" role="status" class="empty-state">
          <p>{{ $t('watchlist.empty') }}</p>
          <RouterLink v-if="!isSearch" to="/" class="button-secondary mt-5">{{ $t('watchlist.browse') }}</RouterLink>
        </div>
        <nav v-if="page > 1 || hasNext" class="mt-10 flex items-center justify-between gap-4" :aria-label="$t('library.pagination')">
          <RouterLink v-if="page > 1" :to="destination(page - 1)" class="button-secondary">← {{ $t('common.previous') }}</RouterLink><span v-else></span>
          <RouterLink v-if="hasNext" :to="destination(page + 1)" class="button-secondary">{{ $t('common.next') }} →</RouterLink>
        </nav>
      </template>
    </main>
  </div>
</template>
