<script setup lang="ts">
import { computed, toRef, useId } from "vue";
import { useI18n } from "vue-i18n";
import type { ItemDetail } from "@/api/client";
import { directorNames, directorParts, formatReleaseDate, formatRuntime, formatTmdbScore, formatVoteCount } from "@/services/mediaDisplay";
import CardDetails from "./CardDetails.vue";

type Heading = Partial<Pick<ItemDetail, "series_preview" | "series_id" | "season_number" | "episode_number" | "parent_id">> & Pick<ItemDetail, "title" | "kind" | "credits" | "age_rating" | "metadata_locale" | "release_date" | "year" | "duration_seconds" | "genres" | "tmdb_score" | "tmdb_vote_count">;
const props = defineProps<{ item: Heading }>();
const item = toRef(props, "item");
const i18n = useI18n();
const { t, locale } = i18n;
const seriesLocation = computed(() => {
  const { kind, series_id, parent_id } = item.value;
  if (kind !== "episode" || !series_id) return null;
  const season = parent_id === series_id ? "direct" : parent_id ? String(parent_id) : undefined;
  return { path: `/items/${series_id}`, query: { season } };
});
const directors = computed(() => {
  const credits = item.value?.credits ?? [];
  return directorParts(directorNames(credits), locale.value).map(part => {
    const person = part.name && credits.find(c => c.source === "tmdb" && (c.job ?? c.role) === "Director" && c.name === part.name);
    return { ...part, url: person && /^[1-9]\d*$/.test(String(person.id)) ? `/people/${person.id}` : null };
  });
});
const ratingLabel = computed(() => {
  const media = item.value;
  if (!media?.age_rating) return "";
  const region = media.metadata_locale.split("-")[1];
  const country = new Intl.DisplayNames([locale.value], { type: "region" }).of(region);
  return t("mediaDetail.ageRating", { country, rating: media.age_rating });
});
const votesId = useId();
const votesLabel = computed(() => {
  const count = item.value?.tmdb_vote_count;
  return count ? t("items.tmdbVotes", { votes: formatVoteCount(count, locale.value) }, count) : undefined;
});
const genres = computed(() => item.value?.genres
  .map(genre => typeof genre.name === "string" ? genre.name.trim() : "")
  .filter(Boolean).join(", "));
</script>

<template>
  <header>
    <h1 class="page-heading">
      <RouterLink v-if="seriesLocation && item.series_preview?.title" :to="seriesLocation"
        class="inline-flex max-w-full items-center gap-2 rounded-sm hover:text-primary-300 focus-visible:outline-2 focus-visible:outline-primary-400">
        <span class="wrap-anywhere">{{ item.series_preview.title }}</span>
        <svg aria-hidden="true" class="size-6 shrink-0 text-primary-300" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m9 5 7 7-7 7"/></svg>
      </RouterLink>
      <template v-else>{{ item.kind === 'episode' ? item.series_preview?.title || item.title : item.title }}</template>
    </h1>
    <template v-if="item.kind === 'episode'">
      <div class="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted">
        <RouterLink v-if="seriesLocation && (item.season_number != null || !item.series_preview?.title)" class="text-primary-300 hover:underline" :to="seriesLocation">
          {{ item.season_number == null ? t('items.viewSeries') : t('items.seasonNumber', { number: item.season_number }) }}
        </RouterLink>
        <span v-else-if="item.season_number != null">{{ t('items.seasonNumber', { number: item.season_number }) }}</span>
        <span v-if="item.season_number != null || (seriesLocation && !item.series_preview?.title)" aria-hidden="true">·</span>
        {{ t('items.episodeLabel', { episode: item.episode_number ?? '?' }) }}
      </div>
      <h2 v-if="item.series_preview?.title" class="mt-2 text-xl font-semibold">{{ item.title }}</h2>
    </template>
    <i18n-t :i18n="i18n" v-if="directors.length" keypath="metadata.directedBy" tag="p" class="mt-1 text-sm text-muted">
      <template #names><template v-for="(part,index) in directors" :key="index"><RouterLink v-if="part.url" :to="part.url" :aria-label="part.name" class="hover:text-white hover:underline" :title="part.name">{{ part.text }}</RouterLink><template v-else>{{ part.text }}</template></template></template>
    </i18n-t>
  </header>
  <div class="space-y-2 text-sm text-muted">
    <CardDetails expanded>
      <span v-if="item.age_rating" :title="ratingLabel" :aria-label="ratingLabel" class="rounded-sm border border-white/20 bg-black/50 px-1.5 py-0.5 text-xs font-semibold text-white">{{ item.age_rating }}</span>
      <time v-if="item.kind==='episode' && item.release_date" :datetime="item.release_date">{{ formatReleaseDate(item.release_date,locale) }}</time>
      <span v-else-if="item.year">{{ item.year }}</span>
      <span v-if="item.duration_seconds">{{ formatRuntime(item.duration_seconds, t) }}</span>
      <span v-if="genres">{{ genres }}</span>
    </CardDetails>
    <div v-if="item.tmdb_score || $slots.default" class="flex flex-wrap items-center gap-x-4 gap-y-1">
      <span v-if="item.tmdb_score" :aria-describedby="votesLabel ? votesId : undefined" :tabindex="votesLabel ? 0 : undefined"
        :class="{ 'after:absolute after:-right-2 after:size-0.5 after:translate-x-1/2 after:rounded-full after:bg-muted': $slots.default }" class="group/score relative inline-flex items-center gap-1.5 whitespace-nowrap rounded-sm font-semibold text-white focus-visible:outline-primary-400">
        <img src="/assets/brand/tmdb-compact.svg" alt="TMDB" width="32" height="14" class="h-auto w-8" />
        <span>{{ formatTmdbScore(item.tmdb_score, locale) }}</span>
        <span v-if="votesLabel" :id="votesId" role="tooltip"
          class="pointer-events-none invisible absolute bottom-full left-0 z-20 mb-2 rounded-sm border border-outline bg-surface px-2.5 py-1.5 text-xs font-medium text-foreground opacity-0 shadow-lg transition-opacity group-hover/score:visible group-hover/score:opacity-100 group-focus/score:visible group-focus/score:opacity-100">{{ votesLabel }}</span>
      </span>
      <slot />
    </div>
  </div>
</template>
