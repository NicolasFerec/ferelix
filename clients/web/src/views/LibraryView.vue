<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import type { LibrarySort } from "@/api/client";
import { type HomepageRow, type Library, libraries } from "@/api/client";
import CatalogueFilters from "@/components/CatalogueFilters.vue";
import CataloguePreview from "@/components/CataloguePreview.vue";
import CatalogueSort from "@/components/CatalogueSort.vue";
import LibraryFilters from "@/components/LibraryFilters.vue";
import LibraryForm from "@/components/LibraryForm.vue";
import LibraryRefreshButton from "@/components/LibraryRefreshButton.vue";
import LoadingSkeleton from "@/components/LoadingSkeleton.vue";
import MediaRow from "@/components/MediaRow.vue";
import MenuBar from "@/components/MenuBar.vue";
import PosterMenu from "@/components/PosterMenu.vue";
import VirtualLibraryGrid from "@/components/VirtualLibraryGrid.vue";
import { useCatalogueRefresh } from "@/composables/useActivity";
import { collectionSorts, hasSortCaption, legacyRowSorts, newSeed, rowDestination, sorts, useCatalogueFilters } from "@/composables/useCatalogueFilters";
import { provideCataloguePreview } from "@/composables/useCataloguePreview";
import { useToast } from "@/composables/useToast";
import { useUser } from "@/composables/useUser";

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const { user, loadUser, isAdmin } = useUser();
const toast = useToast();
const filters = useCatalogueFilters();
const hasFilters = computed(() => Object.keys(filters.value).some(key => key !== "available_titles"));
const showFilters = ref(!!filters.value.advanced);
const library = ref<Library | null>(null);
const rows = ref<HomepageRow[]>([]);
const requestBusy = ref(false);
const loading = ref(true);
const error = ref("");
const revision = ref(0);
const libraryId = computed(() => Number(route.params.id));
watch([libraryId, () => route.query.tab], () => { showFilters.value = !!filters.value.advanced; });
const editing = ref(false);
const scanning = ref(false);
const menuRevision = ref(0);
watch(libraryId, () => { editing.value = false; library.value = null; });

function savedLibrary(saved: Library) {
  editing.value = false;
  menuRevision.value++;
  toast.success(t("libraries.updateSuccess"));
  if (saved.id !== libraryId.value) return;
  if (!saved.enabled) {
    void router.replace("/");
    return;
  }
  library.value = saved;
  revision.value++;
}

async function scanLibrary() {
  if (scanning.value || !isAdmin.value || !library.value) return;
  scanning.value = true;
  try {
    await libraries.scanLibrary(library.value.id);
    toast.primary(t("libraries.scanStarted"));
  } catch {
    toast.error(t("libraries.scanFailed"));
  } finally {
    scanning.value = false;
  }
}

const tabs = [
  { id: "recommended", label: "library.recommended" },
  { id: "library", label: "library.title" },
  { id: "collections", label: "library.collections" },
] as const;
type LibraryTab = (typeof tabs)[number]["id"];
const activeTab = ref<LibraryTab>("recommended");
const ready = ref(!!user.value);
if (!ready.value) void loadUser().finally(() => { ready.value = true; });

watch([ready, libraryId, () => user.value?.id, () => route.query.tab], ([loaded, id, userId, tab]) => {
  if (!loaded || !Number.isSafeInteger(id) || id <= 0) return;
  const explicit = tabs.find(entry => entry.id === tab)?.id;
  let selected = explicit ?? "recommended";
  if (userId != null) {
    const key = `ferelix:user:${userId}:library:${id}:tab`;
    try {
      if (explicit) localStorage.setItem(key, explicit);
      else {
        const saved = localStorage.getItem(key);
        selected = tabs.find(entry => entry.id === saved)?.id ?? "recommended";
      }
    } catch {
      // Navigation still works when browser storage is disabled.
    }
  }
  activeTab.value = selected;
  // Pin this history entry so Back still restores it after another tab is selected.
  if (!explicit || route.query.page !== undefined) void router.replace({ query: { ...route.query, tab: selected, page: undefined }, hash: route.hash });
}, { immediate: true });
const collections = computed(() => activeTab.value === "collections");
const gridFilters = computed(() => collections.value ? {} : filters.value);
const sortOptions = computed(() => collections.value ? collectionSorts : filters.value.row_id ? legacyRowSorts : sorts);
const sort = ref<LibrarySort>("title");
const sortKey = computed(() => user.value ? `ferelix:user:${user.value.id}:library:${libraryId.value}:${collections.value ? "collections:" : ""}sort` : null);
const requestedSort = computed(() => collections.value ? route.query.collectionSort : route.query.sort);
watch([sortKey, requestedSort, sortOptions], ([key, requested, options]) => {
  if (options.some(option => option.forward === requested || option.reverse === requested)) {
    sort.value = requested as LibrarySort;
    return;
  }
  sort.value = "title";
  try {
    const saved = key && localStorage.getItem(key);
    if (saved && sortOptions.value.some(option => option.forward === saved || option.reverse === saved)) sort.value = saved as LibrarySort;
  } catch {
    // Storage is optional.
  }
}, { immediate: true });
const seedKey = computed(() => collections.value ? "collectionSeed" : "seed");
const seed = ref<number>();
watch([sort, seedKey, () => route.query[seedKey.value], activeTab, ready], ([order, key, raw, tab, loaded]) => {
  if (!loaded || tab === "recommended" || order !== "random") {
    seed.value = undefined;
    return;
  }
  if (typeof raw === "string" && /^\d{1,10}$/.test(raw) && Number(raw) <= 0xffffffff) {
    seed.value = Number(raw);
    return;
  }
  seed.value = newSeed();
  void router.replace({ query: { ...route.query, tab, [key]: seed.value, [collections.value ? "collectionSort" : "sort"]: order } });
}, { immediate: true });

function changeSort(value: LibrarySort) {
  const key = seedKey.value;
  if (value === "random" || requestedSort.value !== undefined) {
    void router.replace({ query: {
      ...route.query,
      [collections.value ? "collectionSort" : "sort"]: value,
      [key]: value === "random" ? newSeed() : undefined,
    } });
  } else {
    sort.value = value;
  }
  if (value === "row" || value === "row_reverse") return;
  try {
    if (sortKey.value) localStorage.setItem(sortKey.value, value);
  } catch {
    // Retain the current choice for this view.
  }
}
const gridKind = computed(() => collections.value ? "collection" : library.value?.library_type === "movie" ? "movie" : "series");
const gridKey = computed(() => !library.value ? "" : JSON.stringify([libraryId.value, gridKind.value, sortKey.value, sort.value, seed.value, gridFilters.value]));
const total = ref<number>();
const restore = ref<{ index: number; delta: number }>();
watch([gridKey, activeTab, ready], ([key, tab, loaded]) => {
  total.value = undefined;
  restore.value = undefined;
  if (!loaded || !key || tab === "recommended") return;
  const saved = window.history.state?.libraryGrid;
  if (saved?.key === key) {
    restore.value = saved;
    showFilters.value = saved.expanded;
  }
  if (saved) window.history.replaceState({ ...window.history.state, libraryGrid: null }, "");
}, { immediate: true });
function remember(index: number, delta: number) {
  window.history.replaceState({ ...window.history.state,
    libraryGrid: { key: gridKey.value, index, delta, expanded: showFilters.value } }, "");
}
function destination(tab: LibraryTab) {
  return { query: { ...route.query, tab, page: undefined } };
}
function displayName(row: HomepageRow) {
  if (row.name === "Recently Released in %LIBRARY_NAME%") {
    return t(library.value?.library_type === "movie" ? "recommendationRows.recentMovies" : "recommendationRows.recentSeries");
  }
  return row.name.startsWith("Recently Added") ? t("recommendationRows.recentlyAdded") : row.display_name;
}

let recommendationSeed: number | undefined;
const live = ref(0);
useCatalogueRefresh(() => { if (!error.value && activeTab.value === "recommended") live.value++; }, requestBusy);
watch([libraryId, activeTab, revision, ready, live], async (next, previous, onCleanup) => {
  if (!ready.value) return;
  if (activeTab.value === "recommended" && (previous?.[0] !== libraryId.value || previous?.[1] !== "recommended" || recommendationSeed === undefined)) {
    recommendationSeed = newSeed();
  }
  const background = previous && next[4] !== previous[4] && next.every((v,i)=>i === 4 || v===previous[i]);
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  requestBusy.value = true;
  loading.value = !background && (library.value?.id !== libraryId.value || (activeTab.value === "recommended" && (previous?.[1] !== "recommended" || !rows.value.length)));
  error.value = "";
  try {
    if (!Number.isSafeInteger(libraryId.value) || libraryId.value <= 0) throw new Error(t("library.invalidId"));
    if (library.value?.id !== libraryId.value) {
      const id = libraryId.value;
      const availableLibraries = await libraries.getLibraries();
      controller.signal.throwIfAborted();
      library.value = availableLibraries.find(item => item.id === id) || null;
    }
    if (!library.value) throw new Error(t("library.notFound"));
    if (activeTab.value === "recommended") {
      const response = await libraries.getLibraryRows(libraryId.value, controller.signal, recommendationSeed);
      controller.signal.throwIfAborted();
      rows.value = response.filter(row => row.items.length > 0);
    }
  } catch (cause) {
    if (!background && !controller.signal.aborted) error.value = cause instanceof Error ? cause.message : t("library.loadFailed");
  } finally {
    if (!controller.signal.aborted) { loading.value = false; requestBusy.value = false; }
  }
}, { immediate: true });
const preview = provideCataloguePreview(() => activeTab.value === "recommended" ? rows.value.flatMap(row => row.items) : []);
</script>

<template>
  <div class="min-h-screen bg-background">
    <MenuBar :key="menuRevision" />
    <main id="main-content" class="page-shell library-page">
      <header :class="{ 'over-preview': preview }" class="library-tabs mb-8 grid grid-cols-1 items-baseline gap-y-2 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] md:gap-x-5">
        <div class="flex min-w-0 items-center gap-2">
          <h1 class="truncate text-3xl font-semibold tracking-tight text-white" :title="library?.name">
            <span v-if="loading && !library" aria-hidden="true" class="inline-block h-7 w-24 rounded-sm bg-white/10 align-middle motion-safe:animate-pulse" />
            <span :class="{ 'sr-only': loading && !library }">{{ library?.name || $t('library.title') }}</span>
          </h1>
          <PosterMenu v-if="library && isAdmin" :key="library.id" inline :label="$t('libraries.actionsLabel')" v-slot="{ dismiss }">
            <button type="button" class="block w-full rounded-sm px-3 py-2.5 text-left text-sm hover:bg-white/5 focus-visible:bg-white/5"
              @click="dismiss(); editing = true">{{ $t('libraries.edit') }}</button>
            <button type="button" class="block w-full rounded-sm px-3 py-2.5 text-left text-sm hover:bg-white/5 focus-visible:bg-white/5 disabled:opacity-50"
              :disabled="scanning" @click="dismiss(); scanLibrary()">{{ $t('libraries.actions.scan') }}</button>
            <LibraryRefreshButton :library-id="library.id" class="block w-full rounded-sm px-3 py-2.5 text-left text-sm hover:bg-white/5 focus-visible:bg-white/5" @dismiss="dismiss" />
          </PosterMenu>
        </div>
        <nav class="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 sm:gap-x-6" :aria-label="$t('library.title')">
          <RouterLink v-for="tab in tabs" :key="tab.id" :to="destination(tab.id)"
            :aria-current="activeTab === tab.id ? 'page' : 'false'"
            class="inline-flex min-h-11 items-center border-b-2 text-sm sm:text-xl font-semibold tracking-tight transition-[color] focus-visible:outline-2 focus-visible:outline-white"
            :class="activeTab === tab.id ? 'border-primary-400 text-white' : 'border-transparent text-muted hover:text-white'">
            {{ $t(tab.label) }}
          </RouterLink>
        </nav>
      </header>
      <LibraryForm v-if="editing && library && isAdmin" :library="library" @close="editing = false" @saved="savedLibrary" />
      <div v-if="activeTab !== 'recommended'" class="library-controls mb-5 flex min-h-10 flex-wrap items-center gap-3 text-sm text-muted">
        <LibraryFilters v-if="!collections" :key="libraryId" :inert="!library" v-model="filters" v-model:advanced="showFilters"
          :library-id="libraryId" :kind="library?.library_type === 'movie' ? 'movie' : 'series'" />
        <div class="inline-flex items-center gap-2">
          <CatalogueSort :options="sortOptions" :model-value="sort" @update:model-value="changeSort" @reshuffle="changeSort('random')" />
          <span v-if="total != null" class="shrink-0 rounded-sm bg-white/10 px-2 py-1 text-xs font-medium tabular-nums text-gray-300" role="status">{{ $t(collections ? 'library.collectionCount' : 'library.titleCount', { count: total }, total) }}</span>
          <span v-else-if="!error" aria-hidden="true" class="h-6 w-16 shrink-0 rounded-sm bg-white/10 motion-safe:animate-pulse" />
        </div>
        <button v-if="!collections && hasFilters" type="button" class="text-primary-300 hover:text-white" @click="filters = {}">{{ $t('filters.reset') }}</button>
      </div>
      <section v-if="activeTab === 'library' && showFilters && library" class="surface-panel mb-6 space-y-4 p-4">
        <CatalogueFilters :key="library.id" v-model="filters" live :library-id="libraryId" :kind="library.library_type === 'movie' ? 'movie' : 'series'" />
      </section>
      <LoadingSkeleton v-if="loading" :caption="activeTab !== 'recommended' && hasSortCaption(sort)" :layout="activeTab === 'recommended' ? 'rows' : 'grid'" />
      <div v-else-if="error" role="alert" class="empty-state"><p class="mb-5 text-red-200">{{ error }}</p><button type="button" class="button-secondary" @click="revision++">{{ $t('common.retry') }}</button></div>
      <template v-else-if="activeTab === 'recommended'">
        <CataloguePreview v-if="preview" :card="preview" />
        <p v-if="!rows.length" class="empty-state">{{ $t('home.noRows') }}</p>
        <MediaRow v-for="row in rows" :key="`${row.playlist_id}-${row.library_id}`" :display-name="displayName(row)" :title-to="rowDestination(row)" :items="row.items" :source-library-id="libraryId" @changed="revision++" />
      </template>
      <VirtualLibraryGrid v-else-if="library" :key="library.id" :query-key="gridKey" :library-id="library.id"
        :kind="gridKind"
        :sort="sort" :seed="seed" :filters="gridFilters" :restore="restore" @remember="remember" @total="total = $event" />
    </main>
  </div>
</template>

<style>
.desktop-menu ~ .library-page {
    --tabs-width: min(27rem, 49cqw);
    .library-tabs {
        position: relative;
        z-index: 31;
        display: flex;
        justify-content: flex-end;
        align-items: center;
        gap: .5rem;
        width: fit-content;
        max-width: var(--tabs-width);
        margin: 0 0 0 auto;
        padding-inline: .75rem;
        border-radius: .75rem;
        background: color-mix(in srgb, var(--color-background) 86%, transparent);
    }
    .library-tabs h1 {
        position: absolute;
        width: 1px;
        height: 1px;
        overflow: hidden;
        clip-path: inset(50%);
    }
    .library-tabs > div { flex-shrink: 0; order: 1; }
    .library-tabs > div:has(h1:only-child) { display: contents; }
    .library-tabs nav { gap: clamp(.5rem, 1.5cqw, 1.5rem); flex-wrap: nowrap; }
    .library-tabs nav a { font-size: clamp(.8125rem, 1.4cqw, 1rem); }
    .library-controls {
        margin-top: -2.75rem;
        margin-right: calc(var(--tabs-width) + 1rem);
        min-height: 2.75rem;
    }
    .over-preview {
        margin-bottom: -2.75rem;
        transform: translate(-.5rem, .5rem);
    }
    .catalogue-preview > div:last-child {
        max-width: min(48rem, calc(100% - var(--tabs-width) - 1rem));
    }
}
@container (width < 44rem) {
    .desktop-menu ~ .library-page .library-tabs {
        padding-inline: .5rem;
        gap: 0;
    }
    .desktop-menu ~ .library-page .library-tabs nav { gap: .5rem; }
    .desktop-menu ~ .library-page .catalogue-preview .button-primary,
    .desktop-menu ~ .library-page .catalogue-preview .button-secondary {
        padding-inline: .75rem;
        font-size: .875rem;
    }
}
@media (min-height: 720px) {
    .desktop-menu ~ .library-page .over-preview {
        position: sticky;
        top: 0;
    }
}
</style>
