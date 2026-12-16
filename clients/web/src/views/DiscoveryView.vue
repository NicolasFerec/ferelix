<script setup lang="ts">
import { useCatalogueRefresh } from "@/composables/useActivity";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import { type FollowedCard, type MediaCardInfo, watchlist } from "@/api/client";
import FollowedTitleCard from "@/components/FollowedTitleCard.vue";
import SearchResults from "@/components/SearchResults.vue";
import MediaList from "@/components/MediaList.vue";
import MenuBar from "@/components/MenuBar.vue";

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
const followed = ref<FollowedCard[]>([]);
const items = ref<MediaCardInfo[]>([]);
const fetching = ref(false);
const requestBusy = ref(false);
const error = ref("");
const hasNext = ref(false);
const revision = ref(0);
function destination(targetPage: number) {
  return { query: { page: String(targetPage) } };
}
const live = ref(0);
useCatalogueRefresh(() => { if (!isSearch.value && !error.value) live.value++; }, requestBusy);
watch(() => [route.name, query.value, page.value, revision.value, live.value], async (next, previous, onCleanup) => {
  const background = previous && next[4] !== previous[4] && next.slice(0,4).every((v,i)=>v===previous[i]);
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  error.value = "";
  if (isSearch.value) {
    items.value = [];
    requestBusy.value = false;
    fetching.value = false;
    hasNext.value = false;
    return;
  }
  if (!background) hasNext.value = false;
  requestBusy.value = true;
  fetching.value = !background;
  try {
    const skip = (page.value - 1) * 48;
    const [cards, saved] = await Promise.all([watchlist.list(skip, 49, controller.signal), watchlist.followed(skip, 48, controller.signal)]);
    controller.signal.throwIfAborted();
    followed.value = saved?.titles ?? [];
    hasNext.value = cards.length > 48 || !!saved?.has_more;
    if (!isSearch.value && !cards.length && !followed.value.length && page.value > 1 && revision.value) {
      void router.replace(destination(page.value - 1));
    }
    items.value = cards.slice(0, 48);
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
      <p v-if="!isSearch" class="mb-8 max-w-2xl text-sm leading-6 text-muted">{{ $t('watchlist.description') }}</p>
      <SearchResults v-if="isSearch && query" :key="JSON.stringify([query, locale, page])" :query="query" :language="locale" :page="page" />
      <p v-if="fetching" role="status" class="empty-state">{{ $t('common.loading') }}</p>
      <div v-else-if="error" role="alert" class="empty-state"><p class="mb-5 text-red-200">{{ error }}</p><button type="button" class="button-secondary" @click="revision++">{{ $t('common.retry') }}</button></div>
      <div v-else-if="isSearch && !query" class="empty-state"><p>{{ $t('discovery.fullPlaceholder') }}</p></div>
      <template v-else-if="!isSearch">
        <div v-if="followed.length" class="mb-9 grid poster-grid">
          <FollowedTitleCard v-for="title in followed" :key="title.kind + title.tmdb_id" :title="title" @changed="revision++" />
        </div>
        <p v-if="items.length && !followed.length" role="status" class="mb-5 text-sm text-muted">{{ $t('library.pageInfo', {page, count:items.length}) }}</p>
        <div v-if="items.length" class="grid poster-grid">
          <MediaList :items="items" @changed="revision++" />
        </div>
        <div v-else-if="!followed.length" role="status" class="empty-state">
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
