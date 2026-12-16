<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { items, metadata, type SuggestionField } from "@/api/client";

const props = defineProps<{
  field: SuggestionField | "collections";
  names: string[];
  label: string;
  inputOnly?: boolean;
}>();
const emit = defineEmits<{ add: [name: string, id?: number]; remove: [index: number] }>();
const { locale } = useI18n();
const countries = computed(() => new Intl.DisplayNames(locale.value, { type: "region" }));
function labelFor(name: string) {
  return props.field === "countries" && /^[A-Z]{2}$/.test(name) ? (countries.value.of(name) ?? name) : name;
}
const query = ref("");
const focused = ref(false);
const collectionIds = new Map<string, number>();
const matches = ref<string[]>([]);
const active = ref(-1);
const id = computed(() => "metadata-" + props.field);
const normalize = (s: string) => s.trim().toLocaleLowerCase();
const options = computed(() =>
  matches.value
    .filter(
      (name) =>
        !props.names.some((n) => normalize(n) === normalize(name)) &&
        (normalize(labelFor(name)).includes(normalize(query.value)) ||
          normalize(name).includes(normalize(query.value))),
    )
    .slice(0, 8),
);
let regions: string[] | undefined;
watch([query, focused], ([text, focus], _, cleanup) => {
  active.value = -1;
  matches.value = [];
  collectionIds.clear();
  if (!focus || !text.trim()) return;
  if (props.field === "countries" && regions) {
    matches.value = regions;
    return;
  }
  const controller = new AbortController();
  const timer = setTimeout(async () => {
    try {
      if (props.field === "collections") {
        const rows = await items.list({ kind: "collection", q: text.trim(), limit: 12 }, controller.signal);
        if (controller.signal.aborted) return;
        for (const row of rows) collectionIds.set(row.title, row.id);
        matches.value = [...collectionIds.keys()];
        return;
      }
      const results = await metadata.suggestions(
        props.field,
        props.field === "countries" ? "" : text.trim(),
        controller.signal,
      );
      if (controller.signal.aborted) return;
      if (props.field === "countries") regions = results;
      matches.value = results;
    } catch {
      /* Free entry remains available when suggestions are offline. */
    }
  }, 220);
  cleanup(() => {
    clearTimeout(timer);
    controller.abort();
  });
});
function add(name: string) {
  const value = name.trim();
  if (!value) return;
  const existing = matches.value.find(
    (n) => normalize(labelFor(n)) === normalize(value) || normalize(n) === normalize(value),
  );
  const result = existing ?? (props.field === "countries" && /^[a-z]{2}$/i.test(value) ? value.toUpperCase() : value);
  if (!props.names.some((n) => normalize(n) === normalize(result) || normalize(labelFor(n)) === normalize(value)))
    emit("add", result, collectionIds.get(result));
  query.value = "";
}
function key(event: KeyboardEvent) {
  if (event.isComposing) return;
  if (event.key === "Enter") {
    event.preventDefault();
    add(options.value[active.value] ?? query.value);
  }
  if (event.key === "Escape" && query.value) {
    event.preventDefault();
    event.stopPropagation();
    query.value = "";
  }
  if (options.value.length && ["ArrowUp", "ArrowDown"].includes(event.key)) {
    event.preventDefault();
    const length = options.value.length;
    active.value =
      event.key === "ArrowDown" ? (active.value + 1) % length : active.value <= 0 ? length - 1 : active.value - 1;
  }
}
</script>
<template>
  <div class="relative min-w-0 flex-1">
    <div
      class="flex min-h-12 flex-wrap items-center gap-1.5 rounded-r-xl border border-outline bg-background px-2.5 py-2 focus-within:border-primary-400"
      :class="{ 'rounded-l-xl': inputOnly }"
    >
      <template v-if="!inputOnly">
        <button
          v-for="(name, i) in names"
          :key="i"
          type="button"
          class="inline-flex max-w-full items-center gap-2 rounded-md bg-primary-400/15 px-2 py-1 text-sm text-primary-100 hover:bg-primary-400/25"
          :aria-label="$t('metadata.remove', { name: labelFor(name) })"
          @click="emit('remove', i)"
        >
          <span class="truncate">{{ labelFor(name) }}</span><span aria-hidden="true">×</span>
        </button>
      </template>
      <input
        :id="id"
        v-model="query"
        role="combobox"
        autocomplete="off"
        aria-autocomplete="list"
        :aria-label="label"
        :aria-expanded="!!options.length"
        :aria-controls="id + '-options'"
        :aria-activedescendant="active >= 0 ? id + '-' + active : undefined"
        maxlength="100"
        class="min-w-20 flex-1 bg-transparent px-1 text-sm focus-visible:outline-none! placeholder:text-muted"
        :placeholder="$t(field === 'collections' ? 'metadata.collectionHint' : 'metadata.add')"
        @focus="focused = true"
        @blur="focused = false"
        @keydown="key"
      />
      <button
        v-if="query.trim()"
        class="px-2 text-primary-300"
        type="button"
        :aria-label="$t('metadata.add')"
        @mousedown.prevent
        @click="add(query)"
      >
        +
      </button>
    </div>
    <ul
      v-if="options.length"
      :id="id + '-options'"
      role="listbox"
      class="relative z-10 mt-1 rounded-lg border border-outline bg-surface-raised p-1 shadow-xl"
    >
      <li
        v-for="(option, i) in options"
        :id="id + '-' + i"
        :key="option"
        role="option"
        :aria-selected="active === i"
        class="cursor-pointer rounded-md px-3 py-2 text-sm hover:bg-white/10 aria-selected:bg-primary-400/20"
        @mousedown.prevent
        @click="add(option)"
      >
        {{ labelFor(option) }}
      </li>
    </ul>
  </div>
</template>
