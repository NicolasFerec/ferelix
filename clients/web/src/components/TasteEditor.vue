<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { reader, type TasteKind, type TasteList, type TasteTitle } from "@/api/client";
import PosterImage from "@/components/PosterImage.vue";
import { useInfiniteGrid } from "@/composables/useInfiniteGrid";
import ModalDialog from "./ModalDialog.vue";

const props = defineProps<{ initial: TasteList }>();
const emit = defineEmits<{ close: []; saved: [list: TasteList] }>();
const { locale } = useI18n();
const draft = ref(new Map(props.initial.titles.map(title => [title.key, title])));
const query = ref("");
const kind = ref<TasteKind>("all");
const results = ref<TasteTitle[]>([]);
const busy = ref(false);
const saving = ref(false);
const pendingSearch = ref(false);
const offline = ref(false);
const failed = ref(false);
const saveError = ref("");
const selected = ref(false);
const scroller = ref<HTMLElement>();

const page = ref(0);
const more = ref(false);
const text = computed(() => query.value.trim());
const titles = computed(() => selected.value
  ? [...draft.value.values()].filter(title => kind.value === "all" || title.key.split(":")[1] === kind.value)
  : results.value);
let previousScroll = 0;
let controller: AbortController | undefined;

function toggle(title: TasteTitle) {
  if (!draft.value.delete(title.key)) draft.value.set(title.key, title);
}

async function load() {
  if (!controller || controller.signal.aborted || busy.value || selected.value) return;
  const { signal } = controller;
  busy.value = true;
  failed.value = false;
  try {
    const result = await reader.search(text.value, locale.value, signal, page.value + 1, kind.value);
    if (signal.aborted) return;
    const known = new Set(results.value.map(title => title.key));
    for (const title of result.titles) {
      if (!known.has(title.key)) results.value.push(title);
      known.add(title.key);
    }
    page.value++;
    offline.value = result.offline;
    more.value = !!result.has_more;
  } catch {
    if (!signal.aborted) failed.value = true;
  } finally {
    if (!signal.aborted) busy.value = false;
  }
}

watch([text, locale, kind], ([q], previous, cleanup) => {
  controller = new AbortController();
  if (previous?.[0] !== q) selected.value = false;
  previousScroll = 0;
  busy.value = failed.value = offline.value = more.value = false;
  page.value = 0;
  results.value = [];
  if (scroller.value) scroller.value.scrollTop = 0;
  pendingSearch.value = q.length >= 2;
  const timer = pendingSearch.value ? setTimeout(() => {
    pendingSearch.value = false;
    void load();
  }, 300) : undefined;
  if (!q) void load();
  cleanup(() => { clearTimeout(timer); controller?.abort(); });
}, { immediate: true });

const { grid, sentinel, visible } = useInfiniteGrid(titles, computed(() => !selected.value && more.value), load, scroller);

async function switchTab(showSelection: boolean) {
  if (selected.value === showSelection) return;
  if (showSelection) previousScroll = scroller.value?.scrollTop ?? 0;
  selected.value = showSelection;
  if (!showSelection && !page.value && text.value.length !== 1) void load();
  await nextTick();
  if (scroller.value) scroller.value.scrollTop = showSelection ? 0 : previousScroll;
}
async function save() {
  if (saving.value) return;
  saving.value = true;
  saveError.value = "";
  try {
    emit("saved", await reader.saveTastes({ revision: props.initial.revision, titles: [...draft.value.values()] }));
  } catch (error) {
    saveError.value = (error as {status?:number}).status === 409 ? "reader.conflict" : "reader.failed";
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ModalDialog width="full" :label="$t('reader.tastes')" :busy="saving" @close="emit('close')">
    <div class="flex shrink-0 flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
      <div class="flex w-full max-w-xl items-center gap-2 sm:flex-1">
        <input v-model="query" type="search" maxlength="120" :disabled="saving" class="field-input min-w-0 flex-1"
        :placeholder="$t('reader.search')" :aria-label="$t('reader.search')" @focus="switchTab(false)" />
        <select v-model="kind" :disabled="saving" :aria-label="$t('reader.kind')" class="field-input max-w-28 sm:max-w-36">
          <option value="all">{{ $t('reader.all') }}</option>
          <option value="movie">{{ $t('reader.movies') }}</option>
          <option value="series">{{ $t('reader.series') }}</option>
        </select>
      </div>
      <div class="inline-flex rounded-lg bg-black/30 p-1 text-sm">
        <button v-for="tab in [false,true]" :key="String(tab)" type="button" class="rounded-md px-3 py-2 font-medium"
          :class="selected===tab ? 'bg-primary-600 text-white' : 'text-muted hover:text-white'"
          :aria-current="selected===tab ? 'true' : undefined" @click="switchTab(tab)">
          {{ tab ? $t('reader.selected') + ' (' + draft.size + ')' : $t(text?'reader.results':'reader.trending') }}
        </button>
      </div>
    </div>
    <div ref="scroller" class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-2 pb-6 sm:px-4">
      <p v-if="offline && !selected" class="mb-3 text-xs text-muted">{{ $t('reader.offline') }}</p>
      <p v-if="!titles.length && selected" class="text-sm text-muted">{{ $t(draft.size ? 'reader.noResults' : 'reader.emptyTastes') }}</p>
      <p v-else-if="!selected && text.length===1" class="text-sm text-muted">{{ $t('reader.short') }}</p>
      <p v-else-if="!selected && page && !more && !titles.length" class="text-sm text-muted">{{ $t('reader.noResults') }}</p>
      <div ref="grid" class="grid poster-grid poster-grid-modal">
        <template v-if="!selected && (busy || pendingSearch) && !visible.length">
          <div v-for="i in 14" :key="'pending-' + i" aria-hidden="true" class="motion-safe:animate-pulse">
            <div class="aspect-2/3 rounded-sm bg-white/10" />
            <div class="mt-2 h-5 w-3/4 rounded-sm bg-white/10" />
            <div class="mt-1 h-4 w-1/2 rounded-sm bg-white/5" />
          </div>
        </template>
        <button v-for="title in visible" :key="title.key" type="button" class="group min-w-0 self-start text-left disabled:opacity-50"
          :disabled="saving" :aria-pressed="draft.has(title.key)" @click="toggle(title)">
          <span class="relative grid aspect-2/3 w-full place-items-center overflow-hidden rounded-sm bg-black/40 text-muted">
            <PosterImage :src="title.poster ? reader.posterUrl(title.poster) : null" class="transition-transform group-hover:scale-105" />
            <span class="absolute inset-0 rounded-sm" :class="draft.has(title.key)?'bg-primary-500/15 ring-3 ring-inset ring-primary-500':'group-hover:ring-2 group-hover:ring-inset group-hover:ring-white/70'" />
            <span class="absolute right-2 top-2 grid size-8 place-items-center rounded-full text-xl text-white" :class="draft.has(title.key)?'bg-primary-600':'bg-black/75 group-hover:bg-primary-600'" aria-hidden="true">{{ draft.has(title.key) ? '✓' : '+' }}</span>
          </span>
          <strong class="mt-2 block truncate text-sm" :title="title.title">{{ title.title }}</strong>
          <span class="mt-1 block text-xs text-muted">{{ [$t('items.kind.'+title.key.split(':')[1]), title.year].filter(Boolean).join(' · ') }}</span>
        </button>
      </div>
      <div v-if="!selected" class="mt-4 text-center text-sm text-muted">
        <p v-if="failed" role="alert">{{ $t('reader.failed') }} <button type="button" class="underline" @click="load">{{ $t('common.retry') }}</button></p>
        <p v-else-if="busy || pendingSearch" role="status" class="sr-only">{{ $t('common.loading') }}</p>
        <div v-else-if="more" ref="sentinel" class="h-px" aria-hidden="true"></div>
      </div>
    </div>
    <template #footer>
      <span v-if="saveError" role="alert" class="text-sm text-red-400">{{ $t(saveError) }}</span>

      <button type="button" class="button-secondary" :disabled="saving" @click="emit('close')">{{ $t('common.cancel') }}</button>
      <button type="button" class="button-primary" :disabled="saving" @click="save">{{ $t('common.save') }}</button>
    </template>
  </ModalDialog>
</template>
