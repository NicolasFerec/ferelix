<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { metadata } from "@/api/client";

type Candidate = Awaited<ReturnType<typeof metadata.preview>>;
const props = defineProps<{
  kind: "movie" | "series" | "collection";
  locale: string;
  provider: string;
  identifier: string;
  candidate?: Candidate;
}>();
const details = ref<Candidate>();
const entry = computed(() => details.value ?? props.candidate);
const expanded = ref(false);
const summary = computed(() => {
  const overview = entry.value?.overview ?? "";
  return !expanded.value && overview.length > 180 ? `${overview.slice(0, 180).trimEnd()}…` : overview;
});
const loading = ref(false);
const failed = ref(false);
const brokenPoster = ref(false);
const lifetime = new AbortController();
const supported = computed(() => ["tmdb", "anidb", "imdb"].includes(props.provider));
const providerName = computed(() => ({ tmdb: "TMDB", anidb: "AniDB", imdb: "IMDb", tvdb: "TVDB" }[props.provider] ?? props.provider));

async function preview() {
  const { provider, identifier, kind, locale } = props;
  if (loading.value || (provider !== "tmdb" && provider !== "anidb" && provider !== "imdb")) return;
  loading.value = true;
  failed.value = false;
  try {
    details.value = await metadata.preview(kind, provider, identifier, locale, lifetime.signal);
    expanded.value = !!props.candidate;
    brokenPoster.value = false;
  } catch {
    if (!lifetime.signal.aborted) failed.value = true;
  } finally {
    loading.value = false;
  }
}
onMounted(() => {
  if (!props.candidate) void preview();
});
onUnmounted(() => lifetime.abort());
</script>

<template>
  <article class="flex items-start gap-4 rounded-sm border border-outline bg-black/15 p-3 sm:p-4">
    <div class="grid aspect-[2/3] w-20 shrink-0 place-items-center overflow-hidden rounded-sm bg-black/40 sm:w-24">
      <img v-if="entry?.poster_url && !brokenPoster" :src="entry.poster_url" alt="" loading="lazy"
        referrerpolicy="no-referrer" class="size-full object-cover" @error="brokenPoster=true" />
      <svg v-else aria-hidden="true" class="size-8 text-muted" viewBox="0 0 24 24" fill="none" stroke="currentColor">
        <rect x="3" y="3" width="18" height="18" rx="2"/><path d="m3 17 6-6 4 4 3-3 5 5"/><circle cx="15" cy="8" r="2"/>
      </svg>
    </div>
    <div class="min-w-0 flex-1 space-y-2">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h4 v-if="entry" class="font-medium break-words">{{ entry.title }} <span v-if="entry.year" class="ml-1 inline-block rounded-sm bg-white/10 px-2 py-0.5 text-sm tabular-nums">{{ entry.year }}</span></h4>
        <span class="text-xs text-muted">{{ providerName }} · {{ identifier }}</span>
      </div>
      <p v-if="entry?.original_title && entry.original_title !== entry.title" class="text-sm text-muted">{{ entry.original_title }}</p>
      <p v-if="entry?.directors?.length" class="text-sm">{{ $t("metadata.directedBy", {names: entry.directors.join(", ")}) }}</p>
      <p v-if="entry?.creators?.length" class="text-sm">{{ $t("metadata.createdBy", {names: entry.creators.join(", ")}) }}</p>
      <p v-if="entry?.runtime" class="text-sm text-muted">{{ $t("metadata.durationMinutes", {count: entry.runtime}) }}</p>
      <p v-if="entry?.overview" class="text-sm leading-relaxed text-muted">{{ summary }}</p>
      <p v-if="failed || !supported" class="text-sm text-muted">{{ $t("metadata.previewFailed") }}</p>
      <div class="flex flex-wrap items-center gap-3">
        <span v-if="loading" class="text-sm text-muted">{{ $t("common.loading") }}</span>
        <button v-else-if="supported && !details" type="button" class="text-sm text-primary-300 hover:underline" @click="preview">
          {{ $t(failed ? "common.retry" : "metadata.details") }}
        </button>
        <button v-else-if="details && entry?.overview && entry.overview.length > 180" type="button"
          class="text-sm text-primary-300 hover:underline" :aria-expanded="expanded" @click="expanded=!expanded">
          {{ $t(expanded ? "metadata.less" : "metadata.more") }}
        </button>
        <slot />
      </div>
    </div>
  </article>
</template>
