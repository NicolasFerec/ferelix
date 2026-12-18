<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import {
  type ArtworkDraft,
  type ArtworkOption,
  type MetadataItem,
  type MetadataJob,
  type MetadataPatch,
  metadata,
} from "@/api/client";
import SeasonMappings from "./SeasonMappings.vue";
import AssociationCandidate from "@/components/AssociationCandidate.vue";
import EpisodeAssociationForm from "@/components/EpisodeAssociationForm.vue";
import MetadataGallery from "@/components/MetadataGallery.vue";
import MetadataLockButton from "@/components/MetadataLockButton.vue";
import MetadataValueInput from "@/components/MetadataValueInput.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import { associationLabel, rankSuggestions } from "@/services/association";

const modalFormId = useId();
const props = defineProps<{
  itemId: number;
  association?: boolean;
  durationSeconds?: number | null;
  poster?: string | null;
  backdrop?: string | null;
}>();
const emit = defineEmits<{ close: []; saved: []; associate: []; associated: [itemId: number] }>();
const { t } = useI18n();
const value = ref<MetadataItem | null>(null);
const pending = ref(false);
const loading = ref(true);
const error = ref("");
const notice = ref("");
const reloadRequired = ref(false);
const draft = ref<Record<string, string>>({});
const locks = ref<string[]>([]);
const searchQuery = ref("");
const searchYear = ref<number | "">("");
const fileMinutes = computed(() => value.value?.kind === "movie" && props.durationSeconds && props.durationSeconds > 0
  ? props.durationSeconds / 60 : undefined);
const currentMatch = computed(() => {
  const item = value.value;
  const ids = item?.provider_ids ?? {};
  const preferred = item?.provider_data?.identification_source;
  const key = typeof preferred === "string" && ids[preferred] ? preferred :
    ["tmdb", "imdb", ...Object.keys(ids)].find((name) => ids[name]);
  return key ? { provider: key, id: ids[key] } : null;
});
const matches = ref<Awaited<ReturnType<typeof metadata.search>>>([]);
const searchLoading = ref(false);
const searched = ref(false);
const widenedSearch = ref(false);
const providerError = ref("");
const providerStatus = ref<Awaited<ReturnType<typeof metadata.providers>> | null>(null);
const lifetime = new AbortController();
let searchRequest: AbortController | undefined;
const supportsYear = computed(() => value.value?.kind !== "collection");
watch([searchQuery, searchYear], () => {
  searchRequest?.abort();
  searchLoading.value = false;
  searched.value = false;
  matches.value = [];
}, { flush: "sync" });
const textFields = [
  "title",
  "original_title",
  "sort_title",
  "tagline",
  "overview",
  "original_language",
  "release_date",
  "season_number",
  "episode_number",
] as const;
const structuredFields = ["aliases", "genres", "keywords", "credits", "studios", "countries"] as const;
const allFields = [...textFields, ...structuredFields];
function isTextFieldVisible(field: string, item: MetadataItem): boolean {
  if (field === "season_number") return !item.can_associate_episode && ["season", "episode"].includes(item.kind);
  if (field === "episode_number") return !item.can_associate_episode && item.kind === "episode";
  return true;
}
const visibleTextFields = computed(() => {
  const item = value.value;
  return item ? textFields.filter((field) => isTextFieldVisible(field, item)) : [];
});
const hiddenNumberingLocks = computed(() => {
  const item = value.value;
  return item?.locked_fields.filter((field) => !isTextFieldVisible(field, item)) ?? [];
});
const searchKind = computed(() => {
  const kind = value.value?.kind;
  return kind === "movie" || kind === "series" || kind === "collection" ? kind : null;
});
const hasProvider = computed(() => providerStatus.value?.tmdb_configured);
const tabs = {
  general: "M4 6h16M4 12h16M4 18h10",
  tags: "M3 3h9l9 9-9 9-9-9z M8 8h.1",
  poster: "M5 2h14v20H5z M5 17l5-6 3 3 3-3 3 3 M10 7h.1",
  backdrop: "M2 5h20v14H2z M2 17l6-6 4 4 4-5 6 7 M8 9h.1",
  advanced: "M3 6h4m4 0h10M3 12h10m4 0h4M3 18h6m4 0h8M7 4h4v4H7zM13 10h4v4h-4zM9 16h4v4H9z",
};
const tab = ref<keyof typeof tabs>("general");
const panel = ref<HTMLElement>();
const tags = ["genres", "keywords", "studios", "countries", "aliases"] as const;
type Tag = (typeof tags)[number];
const lists = ref<Pick<MetadataItem, (typeof structuredFields)[number]>>({
  aliases: [],
  genres: [],
  keywords: [],
  countries: [],
  studios: [],
  credits: [],
});
const collections = ref<NonNullable<MetadataItem["collections"]>>([]);
function addCollection(title: string, id?: number) {
  const existing = value.value?.collections?.find((c) => c.title === title);
  collections.value.push(existing ?? (id ? { title, id } : { title }));
}
function addTag(key: Tag, name: string) {
  if (key === "countries" || key === "aliases") lists.value[key].push(name);
  else lists.value[key].push({ name });
}
const people = computed(() => lists.value.credits.map((entry, index) => ({ entry, index })));
function isActor(e: Record<string, unknown>) {
  return (
    e.group === "cast" ||
    e.department === "Acting" ||
    (!e.group && !e.department && !e.job && e.role !== "Director" && e.source !== "anidb")
  );
}
const directors = computed(() =>
  people.value.filter(({ entry: e }) => !isActor(e) && (e.group === "director" || (e.job ?? e.role) === "Director")),
);
const artwork = ref<ArtworkDraft>({});
const options = ref<ArtworkOption[]>();
const imagesLoading = ref(false);
const imagesFailed = ref(false);
let imageRequest: AbortController | undefined;
async function loadImages() {
  imageRequest?.abort();
  const controller = new AbortController();
  imageRequest = controller;
  imagesLoading.value = true;
  imagesFailed.value = false;
  try {
    const result = await metadata.artworkOptions(props.itemId, controller.signal);
    if (!controller.signal.aborted) options.value = result;
  } catch {
    if (!controller.signal.aborted) imagesFailed.value = true;
  } finally {
    if (!controller.signal.aborted) imagesLoading.value = false;
  }
}
watch(tab, () => {
  if (panel.value) panel.value.scrollTop = 0;
  if ((tab.value === "poster" || tab.value === "backdrop") && !options.value && !imagesLoading.value) void loadImages();
});
const editedFields = computed(() => {
  const item = value.value;
  const fields = new Set<string>();
  if (item) {
    for (const field of textFields) if (draft.value[field] !== String(item[field] ?? "")) fields.add(field);
    for (const field of structuredFields)
      if (JSON.stringify(lists.value[field]) !== JSON.stringify(item[field])) fields.add(field);
    for (const [role, choice] of Object.entries(artwork.value)) if (choice) fields.add(role);
    if (JSON.stringify(collections.value) !== JSON.stringify(item.collections ?? [])) fields.add("collections");
  }
  return fields;
});
function savedLocks(item: MetadataItem): string[] {
  return item.locked
    ? [
        ...new Set([
          ...item.locked_fields,
          ...allFields.filter((field) => isTextFieldVisible(field, item)),
          ...(item.kind === "collection" ? [] : ["collections"]),
          "poster",
          "backdrop",
        ]),
      ]
    : [...item.locked_fields];
}
const dirty = computed(
  () =>
    !!value.value &&
    (editedFields.value.size > 0 || [...locks.value].sort().join() !== savedLocks(value.value).sort().join()),
);
function toggleLock(field: string) {
  locks.value = locks.value.includes(field) ? locks.value.filter((lock) => lock !== field) : [...locks.value, field];
}
function adopt(item: MetadataItem) {
  value.value = item;
  draft.value = Object.fromEntries(textFields.map((field) => [field, String(item[field] ?? "")]));
  const { aliases, genres, keywords, countries, credits, studios } = item;
  lists.value = structuredClone({ aliases, genres, keywords, countries, credits, studios });
  collections.value = [...(item.collections ?? [])];
  artwork.value = {};
  imageRequest?.abort();
  imagesLoading.value = false;
  options.value = undefined;
  if (tab.value === "poster" || tab.value === "backdrop") void loadImages();
  locks.value = savedLocks(item);
}
function errorMessage(cause: unknown) {
  return cause && typeof cause === "object" && "status" in cause && cause.status === 409
    ? t("metadata.conflict")
    : cause instanceof Error
      ? cause.message
      : t("metadata.failed");
}
async function load(): Promise<boolean> {
  loading.value = true;
  error.value = "";
  notice.value = "";
  try {
    const result = await metadata.get(props.itemId, lifetime.signal);
    lifetime.signal.throwIfAborted();
    adopt(result);
    const discovery = result.provider_data?.discovery as { title?: string; year?: number } | undefined;
    searchQuery.value = result.search_title || discovery?.title || result.title;
    searchYear.value = result.search_year ?? (result.search_title ? "" : discovery?.year ?? "");
    reloadRequired.value = false;
    return true;
  } catch (cause) {
    if (!lifetime.signal.aborted) {
      error.value = errorMessage(cause);
      reloadRequired.value = !!value.value;
    }
    return false;
  } finally {
    if (!lifetime.signal.aborted) loading.value = false;
  }
}
async function mutate(action: () => Promise<MetadataItem | MetadataJob>) {
  if (pending.value || reloadRequired.value) return;
  pending.value = true;
  error.value = "";
  notice.value = "";
  try {
    const result = await action();
    if (lifetime.signal.aborted) return;
    // Synchronous edits return the authoritative new revision: no extra GET race.
    if (result && "locked_fields" in result) {
      adopt(result);
      notice.value = t("metadata.saved");
    } else {
      await load();
    }
    emit("saved");
  } catch (cause) {
    if (!lifetime.signal.aborted) {
      error.value = errorMessage(cause);
      if (cause && typeof cause === "object" && "status" in cause && cause.status === 409) reloadRequired.value = true;
    }
  } finally {
    pending.value = false;
  }
}
async function save() {
  if (!value.value) return;
  const changes: Record<string, unknown> = {};
  for (const field of structuredFields) if (editedFields.value.has(field)) changes[field] = lists.value[field];
  for (const field of textFields) {
    if (!editedFields.value.has(field)) continue;
    if (field === "season_number" || field === "episode_number")
      changes[field] = draft.value[field] ? Number(draft.value[field]) : null;
    else changes[field] = field === "title" ? draft.value[field].trim() : draft.value[field] || null;
  }
  const payload: MetadataPatch = {
    expected_revision: value.value.revision,
    changes,
    locked_fields: [...new Set([...locks.value, ...editedFields.value])],
    locked: false,
  };
  if (editedFields.value.has("collections")) payload.collections = collections.value;
  const files = new FormData();
  for (const [role, choice] of Object.entries(artwork.value)) {
    if (choice instanceof File) files.set(role, choice);
    else if (typeof choice === "string") {
      payload.artwork ??= {};
      payload.artwork[role] = choice;
    }
  }
  if (payload.artwork && ["season_number", "episode_number"].some((field) => editedFields.value.has(field))) {
    error.value = t("metadata.saveIdentity");
    return;
  }
  await mutate(() =>
    files.has("poster") || files.has("backdrop")
      ? metadata.updateWithFiles(props.itemId, payload, files)
      : metadata.update(props.itemId, payload),
  );
}
async function search() {
  const kind = searchKind.value;
  if (!value.value || !kind || !hasProvider.value || !searchQuery.value.trim()) return;
  searchRequest?.abort();
  const controller = new AbortController();
  searchRequest = controller;
  searchLoading.value = true;
  searched.value = false;
  error.value = "";
  matches.value = [];
  try {
    const year = supportsYear.value && searchYear.value ? searchYear.value : undefined;
    const query = searchQuery.value.trim();
    const locale = value.value.metadata_locale;
    const lookup = (filter?: number) => metadata.search(query, kind, locale, "tmdb", controller.signal, filter);
    let result = await lookup(year);
    controller.signal.throwIfAborted();
    widenedSearch.value = !!year && result.length === 0;
    if (widenedSearch.value) {
      result = await lookup();
      controller.signal.throwIfAborted();
    }
    matches.value = rankSuggestions(result, query, year, fileMinutes.value);
    searched.value = true;
  } catch (cause) {
    if (!controller.signal.aborted) error.value = errorMessage(cause);
  } finally {
    if (!controller.signal.aborted) searchLoading.value = false;
  }
}
async function saveMappings(mappings: Parameters<typeof metadata.mapSeasons>[2]) {
  const item = value.value;
  if (!item) return;
  await mutate(async () => {
    try {return await metadata.mapSeasons(item.id, item.revision, mappings);}
    catch (cause) {
      if (cause && typeof cause === "object" && "status" in cause && cause.status === 409) throw cause;
      throw new Error(t("matching.invalid"));
    }
  });
}
async function identify(candidate: Awaited<ReturnType<typeof metadata.search>>[number]) {
  if (!value.value) return;
  const revision = value.value.revision;
  await mutate(
    () => metadata.identify(props.itemId, revision, "tmdb", candidate.provider_id),
  );
}
async function loadProviders() {
  providerError.value = "";
  try {
    const result = await metadata.providers(lifetime.signal);
    lifetime.signal.throwIfAborted();
    providerStatus.value = result;
  } catch {
    if (!lifetime.signal.aborted) providerError.value = t("metadata.providersFailed");
  }
}
onMounted(() => {
  void load();
  if (props.association) void loadProviders();
});
onUnmounted(() => {
  lifetime.abort();
  imageRequest?.abort();
  searchRequest?.abort();
});
</script>

<template>
  <ModalDialog
    :label="
      association
        ? $t(associationLabel(value))
        : value
          ? $t('metadata.editTitle', { title: value.title })
          : $t('metadata.edit')
    "
    width="lg"
    :busy="pending"
    @close="emit('close')"
  >
    <div v-if="error" role="alert" class="form-error mb-5">
      <p>{{ error }}</p>
      <button v-if="reloadRequired" type="button" :disabled="pending || loading" class="mt-3 underline" @click="load">
        {{ $t("metadata.reload") }}
      </button>
    </div>
    <p v-if="notice" role="status" class="mb-5 text-sm text-emerald-300">{{ notice }}</p>
    <p v-if="loading" role="status">{{ $t("common.loading") }}</p>
    <button v-else-if="!value" type="button" class="button-secondary" @click="load">{{ $t("common.retry") }}</button>
    <template v-else>
      <p v-if="value.provider_data?.match_issue" role="status" class="mb-4 text-sm text-amber-300">
        {{ $t("matching." + value.provider_data.match_issue) }}
      </p>
      <p v-else-if="value.provider_data?.episode_order === 'alternate'" class="mb-4 text-sm text-muted">{{ $t("matching.alternate") }}</p>
      <fieldset v-if="association && value.can_associate_episode" :disabled="pending || reloadRequired">
        <EpisodeAssociationForm
          :key="value.revision"
          :item="value"
          @conflict="
            reloadRequired = true;
            error = t('metadata.conflict');
          "
          @busy="pending = $event"
          @associated="emit('associated', $event)"
        />
      </fieldset>
      <form v-if="!association" :id="modalFormId" @submit.prevent="save">
        <fieldset
          :disabled="pending || reloadRequired"
          class="-mx-5 -my-5 flex h-[min(100dvh-13rem,35rem)] min-w-0 flex-col sm:-mx-6 md:flex-row"
        >
          <nav
            class="flex shrink-0 gap-1 overflow-x-auto border-b border-outline bg-black/15 p-2 md:w-44 md:flex-col md:border-r md:border-b-0 md:py-4"
          >
            <button
              v-for="(path, key) in tabs"
              :key="key"
              type="button"
              :data-section="key"
              :aria-current="tab === key ? 'page' : undefined"
              class="flex shrink-0 items-center gap-2.5 rounded-lg px-3 py-3 text-sm font-medium whitespace-nowrap transition-colors"
              :class="
                tab === key ? 'bg-primary-400/15 text-primary-300' : 'text-muted hover:bg-white/5 hover:text-white'
              "
              @click="tab = key"
            >
              <svg
                class="size-4"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path :d="path" />
              </svg>
              {{ $t("metadata." + key) }}
            </button>
          </nav>
          <div ref="panel" data-metadata-panel class="min-w-0 flex-1 overflow-y-auto overscroll-contain p-5 sm:p-6">
            <div v-show="tab === 'general'" class="grid gap-5 sm:grid-cols-2" @invalid.capture="tab = 'general'">
              <div
                v-for="field in visibleTextFields"
                :key="field"
                :class="field === 'overview' ? 'sm:col-span-2' : ''"
                class="space-y-2"
              >
                <label :for="`metadata-${field}`" class="field-label">{{ $t(`metadata.fields.${field}`) }}</label>
                <div class="flex">
                  <MetadataLockButton
                    :label="$t(`metadata.fields.${field}`)"
                    :locked="locks.includes(field) || editedFields.has(field)"
                    :automatic="editedFields.has(field)"
                    @toggle="toggleLock(field)"
                  />
                  <input
                    v-if="field === 'release_date' || field === 'season_number' || field === 'episode_number'"
                    :id="`metadata-${field}`"
                    v-model="draft[field]"
                    :type="field === 'release_date' ? 'date' : 'number'"
                    :min="field === 'release_date' ? undefined : 0"
                    class="field-input min-w-0 rounded-l-none"
                  />
                  <MetadataValueInput
                    v-else
                    :key="value.revision"
                    v-model="draft[field]"
                    :field="field"
                    :label="$t('metadata.fields.' + field)"
                  />
                </div>
              </div>
            </div>
            <div v-show="tab === 'tags'" class="space-y-5">
              <div v-if="value.kind !== 'collection'" class="space-y-2">
                <label class="field-label" for="metadata-collections">{{ $t("metadata.collections") }}</label>
                <div class="flex">
                  <MetadataLockButton
                    :label="$t('metadata.collections')"
                    :locked="locks.includes('collections') || editedFields.has('collections')"
                    :automatic="editedFields.has('collections')"
                    @toggle="toggleLock('collections')"
                  />
                  <MetadataValueInput
                    :key="value.revision"
                    field="collections"
                    :label="$t('metadata.collections')"
                    :names="collections.map((c) => c.title)"
                    @add="addCollection"
                    @remove="collections.splice($event, 1)"
                  />
                </div>
              </div>
              <div v-for="field in tags" :key="field" class="space-y-2">
                <label class="field-label" :for="'metadata-' + field">{{ $t("metadata.fields." + field) }}</label>
                <div class="flex">
                  <MetadataLockButton
                    :label="$t('metadata.fields.' + field)"
                    :locked="locks.includes(field) || editedFields.has(field)"
                    :automatic="editedFields.has(field)"
                    @toggle="toggleLock(field)"
                  />
                  <MetadataValueInput
                    :key="value.revision"
                    :field="field"
                    :label="$t('metadata.fields.' + field)"
                    :names="lists[field].map((v) => (typeof v === 'string' ? v : String(v.name ?? '')))"
                    @add="addTag(field, $event)"
                    @remove="lists[field].splice($event, 1)"
                  />
                </div>
              </div>
              <div class="space-y-2">
                <label class="field-label" for="metadata-directors">{{ $t("metadata.directors") }}</label>
                <div class="flex">
                  <MetadataLockButton
                    :label="$t('metadata.credits')"
                    :locked="locks.includes('credits') || editedFields.has('credits')"
                    :automatic="editedFields.has('credits')"
                    @toggle="toggleLock('credits')"
                  />
                  <MetadataValueInput
                    :key="value.revision"
                    field="directors"
                    :label="$t('metadata.directors')"
                    :names="directors.map((d) => String(d.entry.name))"
                    @add="
                      lists.credits.push({ name: $event, role: 'Director', group: 'director', department: 'Directing' })
                    "
                    @remove="lists.credits.splice(directors[$event].index, 1)"
                  />
                </div>
              </div>
            </div>
            <MetadataGallery
              v-for="role in ['poster', 'backdrop'] as const"
              v-show="tab === role"
              :key="role"
              v-model="artwork[role]"
              :role="role"
              :current="props[role]"
              :options="options ?? []"
              :loading="imagesLoading"
              :failed="imagesFailed"
              @retry="loadImages"
            >
              <MetadataLockButton
                :label="$t('metadata.' + role)"
                :locked="locks.includes(role) || editedFields.has(role)"
                :automatic="editedFields.has(role)"
                @toggle="toggleLock(role)"
              />
            </MetadataGallery>
            <div v-show="tab === 'advanced'" class="space-y-5">
              <div class="flex flex-wrap items-center justify-between gap-3">
                <h3 class="font-semibold">{{ $t("metadata.fields.provider_ids") }}</h3>
                <button
                  v-if="searchKind || value.can_associate_episode"
                  data-associate
                  type="button"
                  class="button-secondary"
                  :disabled="dirty"
                  @click="emit('associate')"
                >
                  {{ $t(associationLabel(value)) }}
                </button>
              </div>
              <p v-if="dirty && (searchKind || value.can_associate_episode)" class="text-sm text-muted">
                {{ $t("metadata.saveFirst") }}
              </p>
              <dl
                v-if="Object.keys(value.provider_ids).length"
                class="divide-y divide-outline rounded-xl border border-outline px-4"
              >
                <div
                  v-for="(id, key) in value.provider_ids"
                  :key="key"
                  class="flex items-center justify-between gap-4 py-3"
                >
                  <dt class="text-sm uppercase text-muted">{{ key }}</dt>
                  <dd class="select-all font-mono text-sm break-all">{{ id }}</dd>
                </div>
              </dl>
              <p v-else class="text-sm text-muted">{{ $t("metadata.noIds") }}</p>
              <div v-for="field in hiddenNumberingLocks" :key="field" class="flex max-w-sm">
                <MetadataLockButton
                  :label="$t(`metadata.fields.${field}`)"
                  :locked="locks.includes(field)"
                  @toggle="toggleLock(field)"
                />
                <span class="field-input rounded-l-none text-sm">{{ $t(`metadata.fields.${field}`) }}</span>
              </div>
            </div>
          </div>
        </fieldset>
      </form>
      <p v-if="association && !searchKind && !value.can_associate_episode" class="text-sm text-muted">
        {{ $t("metadata.associationUnsupported") }}
      </p>
      <fieldset v-if="association && searchKind" :disabled="pending || reloadRequired" class="space-y-5">
        <p v-if="providerError" role="alert" class="form-error">
          {{ providerError }}
          <button type="button" class="underline" @click="loadProviders">{{ $t("common.retry") }}</button>
        </p>
        <section v-if="currentMatch" class="space-y-3">
          <h3 class="font-semibold">{{ $t("metadata.currentMatch") }}</h3>
          <AssociationCandidate :key="value.revision" :kind="searchKind" :locale="value.metadata_locale"
            :provider="currentMatch.provider" :identifier="currentMatch.id" />
        </section>
        <section class="space-y-4">
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <h3 class="font-semibold">{{ $t("metadata.identify") }}</h3>
            <span v-if="fileMinutes" class="text-sm tabular-nums text-muted">
              {{ $t("metadata.fileRuntime", { count: Math.round(fileMinutes) }) }}
            </span>
          </div>
          <p v-if="providerStatus && !hasProvider" class="text-sm text-muted">
            {{ $t(value.kind === "collection" ? "metadata.collectionProviderUnavailable" : "metadata.providerUnavailable") }}
          </p>
          <form class="flex flex-wrap items-end gap-3" @submit.prevent="search">
            <label class="min-w-36 flex-1 space-y-2">
              <span class="field-label">{{ $t("metadata.fields.title") }}</span>
              <input id="metadata-query" v-model="searchQuery" type="search" class="field-input" required maxlength="200" />
            </label>
            <label v-if="supportsYear" class="w-28 space-y-2">
              <span class="field-label">{{ $t("metadata.year") }}</span>
              <input id="metadata-year" v-model.number="searchYear" type="number" min="1800" max="2200"
                :placeholder="$t('metadata.anyYear')" class="field-input" />
            </label>
            <button type="submit" :disabled="searchLoading || !hasProvider" class="button-primary">
              {{ $t("discovery.action") }}
            </button>
          </form>
          <p v-if="searchLoading" role="status">{{ $t("common.loading") }}</p>
          <p v-if="searched && widenedSearch && matches.length" role="status" class="text-sm text-muted">
            {{ $t("metadata.widenedSearch", { year: searchYear }) }}
          </p>
          <p v-if="searched && !matches.length" role="status" class="text-sm text-muted">
            {{ $t("metadata.noMatches") }}
          </p>
          <ul class="space-y-3">
            <li v-for="candidate in matches" :key="`${candidate.provider}:${candidate.provider_id}`">
              <AssociationCandidate :kind="searchKind" :locale="value.metadata_locale"
                :provider="candidate.provider" :identifier="candidate.provider_id" :candidate="candidate">
                <span v-if="candidate.provider === currentMatch?.provider && candidate.provider_id === currentMatch?.id"
                  class="ml-auto text-sm text-primary-300">{{ $t("metadata.currentMatch") }}</span>
                <button v-else type="button" class="button-secondary ml-auto" @click="identify(candidate)">
                  {{ $t("metadata.identifyAction") }}
                </button>
              </AssociationCandidate>
            </li>
          </ul>
        </section>
        <SeasonMappings v-if="value.kind === 'series' && !value.locked && !value.provider_data?.detached" :key="value.revision"
          :item="value" @save="saveMappings" />
        <div class="flex flex-wrap items-center gap-3">
          <RouterLink to="/dashboard/jobs" class="text-sm text-primary-300">{{ $t("metadata.viewJobs") }} →</RouterLink>
        </div>
      </fieldset>
    </template>
    <template #footer>
      <button type="button" :disabled="pending" class="button-secondary" @click="emit('close')">
        {{ $t("common.cancel") }}
      </button>
      <button
        v-if="value && !association"
        type="submit"
        :form="modalFormId"
        :disabled="pending || loading || reloadRequired || !dirty"
        class="button-primary"
      >
        {{ $t("common.save") }}
      </button>
    </template>
  </ModalDialog>
</template>
