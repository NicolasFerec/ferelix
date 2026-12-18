<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { items as api, type CatalogueFilters, type ItemCard, type LibrarySort } from "@/api/client";
import { useI18n } from "vue-i18n";
import { hasSortCaption } from "@/composables/useCatalogueFilters";
import { formatReleaseDate } from "@/services/mediaDisplay";
import { useCatalogueRefresh } from "@/composables/useActivity";
import { useDelayedLoading } from "@/composables/useDelayedLoading";
import LoadingSkeleton from "./LoadingSkeleton.vue";
import LibraryAlphabet from "./LibraryAlphabet.vue";
import MediaList from "./MediaList.vue";

const props = defineProps<{
  queryKey: string;
  libraryId: number;
  kind: "movie" | "series" | "collection";
  filters: CatalogueFilters;
  sort: LibrarySort;
  seed?: number;
  restore?: { index: number; delta: number };
}>();
const emit = defineEmits<{ total: [count: number]; remember: [index: number, delta: number] }>();
// Keep editorial placeholders in collection and season details only.
const browseFilters = computed(() => props.kind === "collection" ? props.filters : { ...props.filters, available_titles: true });
const grid = ref<HTMLElement>();
const counts = shallowRef<Record<string, number>>({});
const total = computed(() => Object.values(counts.value).reduce((sum, n) => sum + n, 0));
const alphabetical = computed(() => props.sort === "title" || props.sort === "title_desc");
const { t, locale } = useI18n();
const showSortValue = computed(() => hasSortCaption(props.sort));

function sortCaption(value: ItemCard["sort_value"]) {
  if (value == null) return "";
  if (typeof value === "string") {
    if (!value.includes("T")) return formatReleaseDate(value, locale.value);
    const date = new Date(/[+-]\d{2}:\d{2}$|Z$/.test(value) ? value : value + "Z");
    return date.toLocaleDateString(locale.value, { dateStyle: "medium" });
  }
  if (props.sort.startsWith("count")) return t("library.memberCount", { count: value }, value);
  if (props.sort.startsWith("progress")) return value.toLocaleString(locale.value, { style: "percent", maximumFractionDigits: 1 });
  if (props.sort.startsWith("resolution")) {
    if (value === 4320) return "8K";
    if (value === 2160) return "4K";
    return value < 480 ? "SD" : `${value}p`;
  }
  const mbps = value >= 1_000_000;
  return (value / (mbps ? 1_000_000 : 1000)).toLocaleString(locale.value, { maximumFractionDigits: 1 }) + (mbps ? " Mbps" : " Kbps");
}

const columns = ref(1);
const pitch = ref(360);
const gap = ref(32);
const firstRow = ref(0);
const screenRows = ref(1);
const height = computed(() => Math.max(0, Math.ceil(total.value / columns.value) * pitch.value - gap.value));
const blocks = shallowRef(new Map<number, ItemCard[]>());
// Keep only IDs and watch states for blocks visited during an active selection.
type SelectionEntry = Pick<ItemCard, "id" | "watched">;
const selectionIndex = shallowRef<Map<number, SelectionEntry>>();
function indexedCards() {
  const index = new Map(selectionIndex.value);
  for (const [block, cards] of blocks.value) {
    cards.forEach(({ id, watched }, i) => { index.set(block * blockSize.value + i, { id, watched }); });
  }
  return index;
}
function selectionChanged(active: boolean) {
  selectionIndex.value = active ? indexedCards() : undefined;
}
const selectionItems = computed(() => {
  const index = selectionIndex.value ?? indexedCards();
  return [...index.entries()].sort(([a],[b]) => a-b).map(([,entry]) => entry);
});

const indexing = ref(false);
const fetching = ref(false);
const busy = computed(() => indexing.value || fetching.value);
const failed = ref(false);
const generation = ref(0);
const revision = ref(0);
const rowsPerBlock = 10;
const blockSize = computed(() => rowsPerBlock * columns.value);
const start = computed(() => Math.max(0, firstRow.value - 3) * columns.value);
const end = computed(() => Math.min(total.value, (firstRow.value + screenRows.value + 3) * columns.value));
const range = computed(() => ({
  first: Math.floor(start.value / blockSize.value),
  last: Math.floor((end.value - 1) / blockSize.value),
}));
const visible = computed(() => {
  const result: ItemCard[] = [];
  let offset = start.value;
  for (let i = start.value; i < end.value; i++) {
    const card = blocks.value.get(Math.floor(i / blockSize.value))?.[i % blockSize.value];
    if (card) result.push(card);
    else if (!result.length) offset++;
    else break;
  }
  return { cards: result, top: Math.floor(offset / columns.value) * pitch.value };
});

const header = 88;
function measureScroll() {
  if (!grid.value) return;
  const local = header - grid.value.getBoundingClientRect().top;
  firstRow.value = Math.max(0, Math.min(Math.floor(local / pitch.value), Math.ceil(total.value / columns.value) - 1));
}
function remember() {
  if (!grid.value) return;
  emit("remember", firstRow.value * columns.value, grid.value.getBoundingClientRect().top + firstRow.value * pitch.value);
}
function jump(index: number, delta = header) {
  if (!grid.value || !total.value) return;
  const row = Math.floor(Math.min(index, total.value - 1) / columns.value);
  const top = window.scrollY + grid.value.getBoundingClientRect().top + row * pitch.value - delta;
  window.scrollTo({ top: Math.max(0, top), behavior: "instant" });
  measureScroll();
}
function measure() {
  if (!grid.value) return;
  const css = getComputedStyle(grid.value);
  const width = grid.value.getBoundingClientRect().width;
  const count = Number(css.getPropertyValue("--poster-columns")) || 4;
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const posterWidth = width ? (width - (count - 1) * (parseFloat(css.columnGap) || rem)) / count : 180;
  const anchor = firstRow.value * columns.value;
  const delta = grid.value.getBoundingClientRect().top + firstRow.value * pitch.value;
  const previous = pitch.value;
  gap.value = parseFloat(css.rowGap) || 2 * rem;
  // Poster + title margin, title, detail margin and one metadata line.
  pitch.value = posterWidth * 1.5 + (3.25 + (showSortValue.value ? 1.25 : 0)) * rem + gap.value;
  const changed = columns.value !== count;
  if (changed) blocks.value = new Map();
  columns.value = count;
  screenRows.value = Math.ceil(window.innerHeight / pitch.value) + 1;
  if (anchor && (changed || previous !== pitch.value)) {
    firstRow.value = Math.floor(anchor / count);
    void nextTick(() => jump(anchor, delta));
  } else measureScroll();
}

let observer: ResizeObserver | undefined;
onMounted(() => {
  measure();
  if (typeof ResizeObserver !== "undefined") {
    observer = new ResizeObserver(measure);
    if (grid.value) observer.observe(grid.value);
  }
  window.addEventListener("scroll", measureScroll, { passive: true });
  window.addEventListener("resize", measure);
});
onBeforeUnmount(() => {
  observer?.disconnect();
  window.removeEventListener("scroll", measureScroll);
  window.removeEventListener("resize", measure);
});

function refresh() { revision.value++; }
useCatalogueRefresh(refresh, busy);
const displayedKey = ref("");
const switching = computed(() => displayedKey.value !== props.queryKey);
const placeholder = useDelayedLoading(switching, () => visible.value.cards.length > 0);
function fetchBlock(block: number, size: number, signal: AbortSignal) {
  return api.list({
    library_id: props.libraryId, kind: props.kind, sort: props.sort, ...(props.seed == null ? {} : { seed: props.seed }), ...browseFilters.value,
    skip: block * size, limit: size,
  }, signal);
}

let loadedGeneration = -1;
watch([revision, () => props.queryKey], async ([, key], _, cleanup) => {
  const controller = new AbortController();
  cleanup(() => controller.abort());
  failed.value = false;
  indexing.value = true;
  try {
    // Wait for the grid's real column count, then request the window and
    // alphabet together. Publish both in one render for tab/filter changes.
    await nextTick();
    controller.signal.throwIfAborted();
    measure();
    const size = blockSize.value;
    const prefetch = switching.value && !props.restore && !Object.keys(props.filters).length;
    const [result, prefetched] = await Promise.all([
      api.alphabet(props.libraryId, props.kind, controller.signal, browseFilters.value),
      prefetch ? fetchBlock(0, size, controller.signal) : undefined,
    ]);
    controller.signal.throwIfAborted();
    const changed = switching.value;
    if (changed) {
      const initial = prefetched ?? (!props.restore && Object.values(result).some(Boolean)
        ? await fetchBlock(0, size, controller.signal) : undefined);
      controller.signal.throwIfAborted();
      displayedKey.value = key;
      selectionIndex.value = undefined;
      firstRow.value = 0;
      blocks.value = initial && size === blockSize.value ? new Map([[0, initial]]) : new Map();
      loadedGeneration = generation.value + 1;
    }
    counts.value = result;
    emit("total", total.value);
    await nextTick();
    controller.signal.throwIfAborted();
    if (changed && props.restore) jump(props.restore.index, props.restore.delta);
    else measureScroll();
    generation.value++;
  } catch {
    if (!controller.signal.aborted) failed.value = true;
  } finally {
    if (!controller.signal.aborted) indexing.value = false;
  }
}, { immediate: true });

watch([generation, blockSize, () => range.value.first, () => range.value.last, indexing, switching], async ([version, size, first, last], _, cleanup) => {
  if (!version || indexing.value || switching.value) {
    fetching.value = false;
    return;
  }
  const controller = new AbortController();
  cleanup(() => controller.abort());
  const cache = loadedGeneration === version ? blocks.value : new Map<number, ItemCard[]>();
  const next = new Map<number, ItemCard[]>();
  fetching.value = true;
  try {
    await Promise.all(Array.from({ length: Math.max(0, last - first + 1) }, async (_, i) => {
      const block = first + i;
      const cards = cache.get(block) ?? await fetchBlock(block, size, controller.signal);
      next.set(block, cards);
    }));
    controller.signal.throwIfAborted();
    loadedGeneration = version;
    blocks.value = next;
    if (selectionIndex.value) selectionIndex.value = indexedCards();
  } catch {
    if (!controller.signal.aborted) failed.value = true;
  } finally {
    if (!controller.signal.aborted) fetching.value = false;
  }
});
</script>

<template>
  <LibraryAlphabet v-if="alphabetical && total && !switching" :counts="counts" :descending="sort === 'title_desc'"
    :first-visible="firstRow * columns" @jump="jump" />
  <div ref="grid" class="poster-grid relative min-h-24 [overflow-anchor:none]" :style="{ height: placeholder && !total ? '100vh' : height + 'px' }"
    :aria-busy="busy">
    <div v-if="!switching || (!placeholder && !failed)" :inert="switching" class="absolute inset-x-0 grid poster-grid" :style="{ top: visible.top + 'px', gridAutoRows: (pitch - gap) + 'px' }">
      <MediaList @opened="remember" :items="visible.cards" :selection-items="selectionItems" @selecting="selectionChanged" @changed="refresh">
        <template #caption="{ item }">
          <p v-if="showSortValue && 'sort_value' in item && item.sort_value != null" class="mt-1 truncate text-xs leading-4 text-muted">{{ sortCaption(item.sort_value) }}</p>
        </template>
      </MediaList>
    </div>
    <div v-if="failed" role="alert" class="sticky top-24 z-10 bg-background p-4 text-center">
      {{ $t('library.loadFailed') }}
      <button type="button" class="button-secondary" @click="refresh">{{ $t('common.retry') }}</button>
    </div>
    <LoadingSkeleton v-else-if="placeholder || (busy && !visible.cards.length)"
      :row-height="pitch - gap" :caption="showSortValue"
      :count="Math.min(total ? Math.max(0, total - firstRow * columns) : Infinity, (screenRows + 1) * columns)" class="absolute inset-x-0 overflow-hidden"
      :style="{ top: firstRow * pitch + 'px', maxHeight: total ? Math.max(pitch, height - firstRow * pitch) + 'px' : '100vh' }" />
    <p v-else-if="!switching && generation && !total" class="empty-state">{{ $t(kind === 'collection' ? 'library.noCollections' : Object.keys(filters).length ? 'filters.empty' : 'home.noItems') }}</p>
  </div>
</template>
