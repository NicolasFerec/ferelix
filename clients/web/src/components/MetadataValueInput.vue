<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { metadata, type SuggestionField } from "@/api/client";

const props = defineProps<{
  field: Exclude<SuggestionField, "cast"> | "collections";
  names?: string[];
  label: string;
}>();
const model = defineModel<string>();
const emit = defineEmits<{ add: [name: string, id?: number]; remove: [index: number] }>();
const { locale } = useI18n();
const countries = computed(() => new Intl.DisplayNames(locale.value, { type: "region" }));
function labelFor(name: string) {
  return props.field === "countries" && /^[A-Z]{2}$/.test(name) ? (countries.value.of(name) ?? name) : name;
}
type Choice = { title: string; id?: number | null };
const id = computed(() => "metadata-" + props.field);
const query = ref("");
const focused = ref(false);
const matches = ref<Choice[]>([]);
const active = ref(-1);
const typed = ref(false);
const failed = ref(false);
const text = computed(() => (props.names ? query.value : model.value ?? "").trim());
const normalize = (s: string) => s.trim().normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const options = computed(() => {
  const existing = new Set((props.names ?? []).map(normalize));
  const result: Choice[] = [];
  for (const choice of matches.value) {
    const key = normalize(choice.title);
    if (existing.has(key) || (!props.names && choice.title === text.value)) continue;
    if (props.field === "countries" && !normalize(labelFor(choice.title)).includes(normalize(text.value)) &&
        !key.includes(normalize(text.value))) continue;
    existing.add(key);
    result.push(choice);
    if (result.length === 8) break;
  }
  return result;
});
const fieldBox = useTemplateRef<HTMLElement>("fieldBox");
const above = ref(false);
const menuHeight = ref(208);
watch(() => options.value.length > 0, (open, _, cleanup) => {
  const box = fieldBox.value;
  const panel = box?.closest("[data-metadata-panel]");
  if (!open || !box || !panel) return;
  function place() {
    if (!box || !panel) return;
    const bounds = panel.getBoundingClientRect();
    const field = box.getBoundingClientRect();
    const bottom = bounds.bottom - field.bottom - 8;
    const top = field.top - bounds.top - 8;
    above.value = bottom < 208 && top > bottom;
    menuHeight.value = Math.max(48, Math.min(208, above.value ? top : bottom));
  }
  place();
  panel.addEventListener("scroll", place, { passive: true });
  window.addEventListener("resize", place);
  cleanup(() => {
    panel.removeEventListener("scroll", place);
    window.removeEventListener("resize", place);
  });
});
const inputAttrs = computed(() => ({
  id: id.value,
  autocomplete: "off",
  "aria-label": props.label,
  "aria-autocomplete": "list" as const,
  "aria-activedescendant": active.value >= 0 ? id.value + "-" + active.value : undefined,
}));
let regions: Choice[] | undefined;
watch([text, focused, typed], ([term, focus, edited], _, cleanup) => {
  active.value = -1;
  matches.value = [];
  failed.value = false;
  if (!focus || !term || (!props.names && !edited) || term.length > 100) return;
  if (props.field === "overview" && (term.length < 3 || term.includes("\n"))) return;
  if (props.field === "countries" && regions) {
    matches.value = regions;
    return;
  }
  const controller = new AbortController();
  const timer = setTimeout(async () => {
    try {
      const field = props.field;
      const rows = field === "collections"
        ? await metadata.collectionSuggestions(term, controller.signal)
        : (await metadata.suggestions(field, field === "countries" ? "" : term, controller.signal)).map(title => ({ title }));
      if (controller.signal.aborted) return;
      if (field === "countries") regions = rows;
      matches.value = rows;
    } catch {
      if (!controller.signal.aborted) failed.value = true;
    }
  }, 200);
  cleanup(() => {
    clearTimeout(timer);
    controller.abort();
  });
});
function choose(choice: Choice) {
  if (!props.names) {
    typed.value = false;
    model.value = choice.title;
    return;
  }
  const name = choice.title.trim();
  if (!name) return;
  const existing = matches.value.find(row =>
    normalize(labelFor(row.title)) === normalize(name) || normalize(row.title) === normalize(name));
  const result = existing?.title ?? (props.field === "countries" && /^[a-z]{2}$/i.test(name) ? name.toUpperCase() : name);
  if (!props.names.some(n => normalize(n) === normalize(result) || normalize(labelFor(n)) === normalize(name)))
    emit("add", result, choice.id ?? existing?.id ?? undefined);
  query.value = "";
  typed.value = false;
}
function key(event: KeyboardEvent) {
  if (event.isComposing) return;
  if (event.key === "Enter" && (props.names || active.value >= 0)) {
    event.preventDefault();
    choose(options.value[active.value] ?? { title: query.value });
  }
  if (event.key === "Escape" && (query.value || options.value.length)) {
    event.preventDefault();
    event.stopPropagation();
    query.value = "";
    typed.value = false;
  }
  if (options.value.length && ["ArrowUp", "ArrowDown"].includes(event.key)) {
    event.preventDefault();
    const length = options.value.length;
    active.value = event.key === "ArrowDown" ? (active.value + 1) % length : active.value <= 0 ? length - 1 : active.value - 1;
    void nextTick(() => document.getElementById(id.value + "-" + active.value)?.scrollIntoView?.({ block: "nearest" }));
  }
}
</script>
<template>
  <div ref="fieldBox" class="relative min-w-0 flex-1">
    <div v-if="names" class="flex min-h-12 flex-wrap items-center gap-1.5 rounded-r-xl border border-outline bg-background px-2.5 py-2 focus-within:border-primary-400">
      <button v-for="(name, i) in names" :key="i" type="button"
        class="inline-flex max-w-full items-center gap-2 rounded-md bg-primary-400/15 px-2 py-1 text-sm text-primary-100 hover:bg-primary-400/25"
        :aria-label="$t('metadata.remove', { name: labelFor(name) })" @click="emit('remove', i)">
        <span class="truncate">{{ labelFor(name) }}</span><span aria-hidden="true">×</span>
      </button>
      <input v-bind="inputAttrs" :aria-expanded="!!options.length" :aria-controls="options.length ? id + '-options' : undefined" @focus="focused=true" @blur="focused=false; typed=false" @keydown="key" v-model="query" role="combobox" maxlength="100"
        class="min-w-20 flex-1 bg-transparent px-1 text-sm focus-visible:outline-none! placeholder:text-muted"
        :placeholder="$t(field === 'collections' ? 'metadata.collectionHint' : 'metadata.add')" />
      <button v-if="query.trim()" class="px-2 text-primary-300" type="button" :aria-label="$t('metadata.add')"
        @mousedown.prevent @click="choose({title:query})">+</button>
    </div>
    <textarea v-else-if="field === 'overview'" v-bind="inputAttrs" :aria-expanded="!!options.length" :aria-controls="options.length ? id + '-options' : undefined" @focus="focused=true" @blur="focused=false; typed=false" @keydown="key" v-model="model" rows="4"
      class="field-input min-w-0 rounded-l-none" @input="typed=true"></textarea>
    <input v-else v-bind="inputAttrs" :aria-expanded="!!options.length" :aria-controls="options.length ? id + '-options' : undefined" @focus="focused=true" @blur="focused=false; typed=false" @keydown="key" v-model="model" type="text" role="combobox" :required="field === 'title'"
      class="field-input min-w-0 rounded-l-none" @input="typed=true" />
    <div v-if="options.length" :id="id + '-options'" role="listbox" :aria-label="label"
      :class="above ? 'bottom-full mb-1' : 'top-full mt-1'"
      :style="{ maxHeight: menuHeight + 'px' }"
      class="absolute inset-x-0 z-20 overflow-y-auto overscroll-contain rounded-lg border border-outline bg-surface-raised p-1 shadow-xl">
      <button type="button" tabindex="-1" v-for="(option, i) in options" :id="id + '-' + i" :key="option.title" role="option"
        :aria-selected="active === i"
        class="block w-full text-left cursor-pointer rounded-md px-3 py-2 text-sm hover:bg-white/10 aria-selected:bg-primary-400/20"
        @mousedown.prevent @click="choose(option)">
        <span class="line-clamp-2 break-words">{{ labelFor(option.title) }}</span>
      </button>
    </div>
    <p v-if="failed" role="status" class="mt-1 text-xs text-muted">{{ $t('metadata.suggestionsFailed') }}</p>
  </div>
</template>
