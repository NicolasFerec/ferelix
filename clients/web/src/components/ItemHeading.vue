<script setup lang="ts">
import { computed, toRef, useId } from "vue";
import { useI18n } from "vue-i18n";
import type { ItemDetail } from "@/api/client";
import { directorNames, directorParts, formatReleaseDate, formatRuntime, formatVoteCount } from "@/services/mediaDisplay";
import CardDetails from "./CardDetails.vue";

type Heading = Partial<Pick<ItemDetail, "series_preview" | "series_id" | "season_number" | "episode_number" | "parent_id">> & Pick<ItemDetail, "title" | "kind" | "credits" | "age_rating" | "metadata_locale" | "release_date" | "year" | "duration_seconds" | "genres" | "tmdb_score" | "tmdb_vote_count">;
const props = defineProps<{ item: Heading }>();
const item = toRef(props, "item");
const { t, locale } = useI18n();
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
    <template v-if="item.kind === 'episode'">
      <h1 class="page-heading">{{ item.series_preview?.title || item.title }}</h1>
      <div class="mt-2 flex items-center gap-2 text-sm text-muted">
        <RouterLink v-if="item.series_id" class="text-primary-300 hover:underline"
          :to="{ path: `/items/${item.series_id}`, query: { season: item.parent_id === item.series_id ? 'direct' : item.parent_id ? String(item.parent_id) : undefined } }">
          {{ item.season_number == null ? t('items.viewSeries') : t('items.seasonNumber', { number: item.season_number }) }}
        </RouterLink>
        <span v-else-if="item.season_number != null">{{ t('items.seasonNumber', { number: item.season_number }) }}</span>
        <span v-if="item.series_id || item.season_number != null" aria-hidden="true">·</span>
        {{ t('items.episodeLabel', { episode: item.episode_number ?? '?' }) }}
      </div>
      <h2 v-if="item.series_preview?.title" class="mt-2 text-xl font-semibold">{{ item.title }}</h2>
    </template>
    <h1 v-else class="page-heading">{{ item.title }}</h1>
    <i18n-t scope="global" v-if="directors.length" keypath="metadata.directedBy" tag="p" class="mt-1 text-sm text-muted">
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
        <span>{{ (item.tmdb_score / 10).toLocaleString(locale, { style: "percent", maximumFractionDigits: 0 }) }}</span>
        <span v-if="votesLabel" :id="votesId" role="tooltip"
          class="pointer-events-none invisible absolute bottom-full left-0 z-20 mb-2 rounded-sm border border-outline bg-surface px-2.5 py-1.5 text-xs font-medium text-foreground opacity-0 shadow-lg transition-opacity group-hover/score:visible group-hover/score:opacity-100 group-focus/score:visible group-focus/score:opacity-100">{{ votesLabel }}</span>
      </span>
      <slot />
    </div>
  </div>
</template>
