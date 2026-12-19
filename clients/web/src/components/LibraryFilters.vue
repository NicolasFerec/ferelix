<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type CatalogueFacet, type CatalogueFilters, items } from "@/api/client";
import DropdownChevron from "@/components/DropdownChevron.vue";
import { useFloatingDropdown } from "@/composables/useFloatingDropdown";

const props = defineProps<{ libraryId: number; kind: "movie" | "series" }>();
const filters = defineModel<CatalogueFilters>({ required: true });
const advanced = defineModel<boolean>("advanced", { required: true });
const { t } = useI18n();
const presets = ["everything", "unseen", "unmatched", "duplicates"] as const;
const fields: CatalogueFacet[] = ["genre", "year", "decade", "director", "actor", "technology"];
const field = ref<CatalogueFacet>();
const search = ref("");
const input = ref<HTMLInputElement>();
const results = ref<HTMLElement>();
const { isOpen, triggerRef, menuRef, menuStyle, toggle, close, updateMenuPosition } = useFloatingDropdown();
const preset = computed(() => filters.value.preset ?? (filters.value.watched === false ? "unseen" : "everything"));
const values = computed(() => {
  const { genres, actor, director, year_from: from, year_to: to } = filters.value;
  return {
    actor, director, technology: filters.value.technology, genre: genres?.join(", "),
    year: from && from === to ? String(from) : undefined,
    decade: from && from % 10 === 0 && to === from + 9 ? String(from) : undefined,
  };
});
function label(key: CatalogueFacet, value: string) {
  return key === "decade" ? t("filters.decadeLabel", { year: value }) : value;
}
const summary = computed(() => {
  const parts: string[] = [];
  if (filters.value.row_id) parts.push(t("library.rowFilter"));
  if (preset.value !== "everything") parts.push(t(`filters.${preset.value}`));
  for (const key of fields) {
    const value = values.value[key];
    if (value) parts.push(label(key, value));
  }
  if (filters.value.advanced || advanced.value || filters.value.watched === true || filters.value.min_score != null || ((filters.value.year_from || filters.value.year_to) && !values.value.year && !values.value.decade))
    parts.push(t("filters.advanced"));
  return parts.join(" · ") || t("filters.everything");
});
function dismiss() {
  close();
  triggerRef.value?.focus({ preventScroll: true });
}
function choosePreset(key: typeof presets[number]) {
  const next = { ...filters.value };
  delete next.advanced;
  advanced.value = false;
  delete next.preset;
  delete next.watched;
  if (key !== preset.value) {
    if (key === "unseen") next.watched = false;
    else if (key !== "everything") next.preset = key;
  }
  filters.value = key === "everything" ? {} : next;
  dismiss();
}
function choose(key: CatalogueFacet, value: string) {
  const next = { ...filters.value };
  delete next.advanced;
  advanced.value = false;
  const remove = values.value[key] === value;
  delete next.genres;
  delete next.technology;
  delete next.actor;
  delete next.director;
  delete next.year_from;
  delete next.year_to;
  if (!remove) {
    if (key === "genre") next.genres = [value];
    else if (key === "actor" || key === "director" || key === "technology") next[key] = value;
    else {
      next.year_from = Number(value);
      next.year_to = Number(value) + (key === "decade" ? 9 : 0);
    }
  }
  filters.value = next;
  dismiss();
}

const options = ref<string[]>([]);
const sortedOptions = computed(() => {
  const selected = field.value && values.value[field.value];
  if (!selected || !options.value.includes(selected)) return options.value;
  return [selected, ...options.value.filter(value => value !== selected)];
});
const busy = ref(false);
watch(busy, () => updateMenuPosition(), { flush: "post" });
const failed = ref(false);
const more = ref(false);
const retry = ref(0);
const pageSize = 50;
let loadMore: (() => void) | undefined;
watch([field, search, retry, isOpen], ([key, term, , opened], _, cleanup) => {
  loadMore = undefined;
  if (!opened || !key) return;
  const controller = new AbortController();
  options.value = [];
  busy.value = true;
  failed.value = false;
  more.value = false;
  if (results.value) results.value.scrollTop = 0;
  async function load(facet: CatalogueFacet) {
    busy.value = true;
    try {
      const data = await items.filterValues({
        library_id: props.libraryId, kind: props.kind, field: facet, q: term.trim(),
        skip: options.value.length, limit: pageSize + 1,
      }, controller.signal);
      if (controller.signal.aborted) return;
      more.value = data.length > pageSize;
      options.value.push(...data.slice(0, pageSize));
    } catch {
      if (!controller.signal.aborted) failed.value = true;
    } finally {
      if (!controller.signal.aborted) busy.value = false;
    }
  }
  loadMore = () => {
    if (!busy.value && more.value && !failed.value) void load(key);
  };
  const timer = term ? setTimeout(() => void load(key), 200) : undefined;
  if (!term) void load(key);
  cleanup(() => { clearTimeout(timer); controller.abort(); });
});
function onScroll(event: Event) {
  const list = event.target as HTMLElement;
  if (list.scrollHeight - list.scrollTop - list.clientHeight < 100) loadMore?.();
}
watch(isOpen, opened => {
  if (!opened) field.value = undefined;
});
watch(field, async (current, previous) => {
  search.value = "";
  await nextTick();
  updateMenuPosition();
  if (current) input.value?.focus({ preventScroll: true });
  else if (previous) menuRef.value?.querySelector<HTMLElement>(`[data-field="${previous}"]`)?.focus();
});
async function navigate(event: KeyboardEvent) {
  if (!isOpen.value) {
    toggle();
    await nextTick();
  }
  const buttons = (field.value ? results.value : menuRef.value)?.querySelectorAll("button");
  if (!buttons?.length) return;
  const index = Array.from(buttons).findIndex(button => button === document.activeElement);
  if (index === 0 && field.value && event.key === "ArrowUp") input.value?.focus();
  else if (index === -1) buttons[event.key === "ArrowDown" ? 0 : buttons.length - 1].focus();
  else buttons[(index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length].focus();
}
function leave(event: FocusEvent) {
  if (event.relatedTarget instanceof Node && !(event.currentTarget as HTMLElement).contains(event.relatedTarget)) close();
}
</script>

<template>
  <fieldset class="min-w-0" :aria-label="$t('filters.title')" @focusout="leave" @keydown.down.prevent="navigate" @keydown.up.prevent="navigate" @keydown.esc.stop.prevent="field ? field = undefined : dismiss()">
    <button ref="triggerRef" type="button" :aria-expanded="isOpen" :title="summary"
      class="dropdown-trigger max-w-64"
      @click="toggle">
      <span class="sr-only">{{ $t('filters.title') }}</span>
      <span class="truncate">{{ summary }}</span>
      <DropdownChevron :open="isOpen" />
    </button>
    <div v-if="isOpen" ref="menuRef" :style="menuStyle"
      class="fixed z-50 flex w-64 flex-col overflow-y-auto rounded-md border border-outline bg-surface-raised py-1 text-sm text-foreground shadow-xl">
      <template v-if="!field">
        <button v-for="key in presets" :key="key" type="button" class="choice" :aria-pressed="preset === key && !filters.advanced" @click="choosePreset(key)">
          {{ $t('filters.' + key) }}
        </button>
        <hr class="my-1 border-outline" />
        <button v-for="key in fields" :key="key" type="button" class="choice" :data-field="key"
          :aria-pressed="!!values[key]" @click="field = key">{{ $t('filters.' + key) }}</button>
        <hr class="my-1 border-outline" />
        <button type="button" class="choice" :aria-pressed="advanced" @click="advanced = !advanced; dismiss()">{{ $t('filters.advanced') }}</button>
      </template>
      <template v-else>
        <button type="button" class="choice justify-start! gap-2 font-semibold" @click="field = undefined">
          <svg aria-hidden="true" class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m15 5-7 7 7 7"/></svg>
          {{ $t('filters.' + field) }}
        </button>
        <input ref="input" v-model="search" type="search" maxlength="250" @keydown.enter.prevent="results?.querySelector('button')?.click()"
          :aria-label="$t('filters.search', { field: $t('filters.' + field) })" :placeholder="$t('filters.search', { field: $t('filters.' + field) })"
          class="mx-3 my-2 rounded-md border border-outline bg-background px-2 py-1.5" />
        <div ref="results" class="max-h-80 overflow-y-auto overscroll-contain border-t border-outline" @scroll.passive="onScroll">
          <button v-for="option in sortedOptions" :key="option" type="button" class="choice" :aria-pressed="values[field] === option"
            @click="choose(field, option)">{{ label(field, option) }}</button>
          <p v-if="busy" role="status" class="px-4 py-2 text-muted">{{ $t('common.loading') }}</p>
          <button v-else-if="failed" class="choice" type="button" @click="retry++">{{ $t('common.retry') }}</button>
          <p v-else-if="!options.length" class="px-4 py-2 text-muted">{{ $t('filters.noValues') }}</p>
        </div>
      </template>
    </div>
  </fieldset>
</template>

<style scoped>
@reference "../style.css";
.choice {
  @apply flex w-full shrink-0 items-center justify-between px-4 py-2 text-left text-gray-300 hover:bg-white/5 focus-visible:bg-white/10 aria-pressed:text-primary-300;
}
.choice[aria-pressed="true"]::after {
  content: "";
  @apply ml-2 h-3 w-1.5 shrink-0 rotate-45 border-r-2 border-b-2 border-current;
}
</style>
