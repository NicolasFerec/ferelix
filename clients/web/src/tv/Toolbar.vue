<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { items } from "../api/client";
import { collectionSorts, legacyRowSorts, sorts } from "../composables/useCatalogueFilters";
import { active } from "../services/viewerAccounts";
import { catalogueQuery, letters, libraryQuery } from "./catalogue";
import Filters from "./Filters.vue";
import Panel from "./Panel.vue";

const props = defineProps<{ library?: number; kind: string; query?: string; name: string }>();
const emit = defineEmits<{ apply: [query: string, offset?: number] }>();
const { t } = useI18n();
const filters = ref(false),
    alphabet = ref(false),
    failed = ref(false);
const params = computed(() => new URLSearchParams(props.query));
const sort = computed(() => params.value.get("sort") || (props.library ? "title" : "added"));
const collections = computed(() => params.value.get("kind") === "collection");
const entries = ref<ReturnType<typeof letters>>([]);
const options = computed(() =>
    !props.library
        ? sorts.filter((s) => ["title", "added", "release"].includes(s.forward))
        : collections.value
          ? collectionSorts
          : params.value.has("row_id")
            ? legacyRowSorts
            : sorts,
);
const choices = computed(() =>
    options.value.flatMap((s) => (s.forward === s.reverse ? [s.forward] : [s.forward, s.reverse])),
);
function label(key: string) {
    const option = options.value.find((s) => s.forward === key || s.reverse === key);
    if (!option) return key;
    return (
        t("web." + option.label) + (option.forward === option.reverse ? "" : key === option.desc ? " ↓" : " ↑")
    );
}
function storageKey(kind: string) {
    return ["tv.sort", active.value?.id, props.library, kind].join(".");
}
function index(kind: string) {
    if (!props.library) return;
    const query = new URLSearchParams(libraryQuery(props.library, kind));
    const saved = localStorage.getItem(storageKey(kind));
    if (saved) query.set("sort", saved);
    emit("apply", query.toString());
}
function order(key: string) {
    const query = new URLSearchParams(props.query);
    query.set("sort", key);
    if (props.library && !query.has("row_id"))
        localStorage.setItem(storageKey(query.get("kind") || props.kind), key);
    if (key === "random") query.set("seed", String(Math.floor(Math.random() * 4294967296)));
    emit("apply", query.toString());
}
async function jump() {
    const query = new URLSearchParams(props.query);
    query.delete("seed");
    query.delete("sort");
    alphabet.value = true;
    failed.value = false;
    try {
        entries.value = letters(
            await items.alphabet(
                props.library!,
                query.get("kind") as "movie" | "series" | "collection",
                AbortSignal.timeout(30000),
                catalogueQuery(query.toString()),
            ),
            sort.value === "title_desc",
        );
    } catch {
        failed.value = true;
    }
}
</script>
<template>
    <section class="tools">
        <h2>{{ name }}</h2>
        <template v-if="library">
            <button type="button" @click="emit('apply', '')">{{ t("web.library.recommended") }}</button>
            <button type="button" @click="index(kind)">
                {{ t(kind === "series" ? "web.reader.series" : "web.reader.movies") }}
            </button>
            <button type="button" @click="index('collection')">
                {{ t("web.library.collections") }}
            </button>
        </template>
        <template v-if="query || !library">
            <select
                :aria-label="t('web.library.sortBy')"
                :value="sort"
                @change="order(($event.target as HTMLSelectElement).value)"
            >
                <option v-for="key in choices" :key="key" :value="key">{{ label(key) }}</option>
            </select>
            <button type="button" v-if="library && !collections" @click="filters = true">
                {{ t("web.filters.title") }}
            </button>
            <button type="button" v-if="library && sort.startsWith('title')" @click="jump">
                {{ t("web.library.alphabet") }}
            </button>
        </template>
        <Filters v-if="filters" :query="query || ''" @close="filters = false" @apply="emit('apply', $event)" />
        <Panel v-if="alphabet" @close="alphabet = false"
            ><h2>{{ t("web.library.alphabet") }}</h2>
            <p v-if="failed">{{ t("error") }}</p>
            <button
                type="button"
                v-for="letter in entries"
                :key="letter.key"
                @click="emit('apply', query || '', letter.offset)"
            >
                {{ letter.key }}
            </button>
        </Panel>
    </section>
</template>
