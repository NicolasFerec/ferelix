<script setup lang="ts">
import { computed, shallowRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { type ItemDetail, items } from "@/api/client";
import { type PreviewCard, previewId } from "@/composables/useCataloguePreview";
import { formatRuntime, getMediaTitleInfo } from "@/services/mediaDisplay";
import { isPlaybackContainer, playbackLabel, posterPlayback } from "@/services/posterPlayback";
import TrailerButton from "./TrailerButton.vue";

const props = defineProps<{ card: PreviewCard }>();
const route = useRoute();
const { t } = useI18n();
const detail = shallowRef<ItemDetail>();
const cache = new Map<number, ItemDetail>();
const id = computed(() => previewId(props.card));
const continuation = shallowRef<Awaited<ReturnType<typeof items.continuation>>>();
watch(() => props.card, async (card, _previous, cleanup) => {
  const request = new AbortController();
  cleanup(() => request.abort());
  const key = previewId(card);
  continuation.value = undefined;
  detail.value = undefined;
  if (!key) return;
  try {
    const data = cache.get(key) ?? await items.get(key, request.signal);
    if (request.signal.aborted) return;
    if (!cache.has(key) && cache.size >= 24) cache.delete(cache.keys().next().value ?? key);
    cache.set(key, data);
    detail.value = data;
    if (isPlaybackContainer(data) && data.availability === "available") {
      const result = await items.continuation(key, "continue", request.signal);
      if (!request.signal.aborted) continuation.value = result;
    }
  } catch {
    // Keep the card and its detail link usable if supplemental metadata is unavailable.
  }
}, { immediate: true });
const item = computed(() => "file_name" in props.card ? detail.value : props.card);
const title = computed(() => props.card.series_preview?.title || detail.value?.series_preview?.title ||
  props.card.title || ("file_name" in props.card ? getMediaTitleInfo(props.card.file_name).title : ""));
const image = computed(() => items.artworkUrl(detail.value?.backdrop_url || props.card.series_preview?.poster_url || props.card.poster_url));
const metadata = computed(() => {
  const data = detail.value;
  const seconds = ("file_name" in props.card ? props.card.duration : props.card.duration_seconds)
    ?? continuation.value?.item?.duration_seconds;
  const genres = data?.genres?.map(g => g.name).filter(name => typeof name === "string").slice(0, 3);
  return [props.card.year ?? data?.year, seconds ? formatRuntime(seconds, t) : null, genres?.join(", "), data?.age_rating].filter(Boolean).join("   ·   ");
});
const episode = computed(() => {
  const value = item.value;
  if (value?.kind !== "episode") return "";
  const number = t("items.episodeNumber", { season: value.season_number ?? "?", episode: value.episode_number ?? "?" });
  return value.title === title.value ? number : `${number}   ·   ${value.title}`;
});
const play = computed(() => {
  const card = props.card;
  const next = continuation.value;
  if (next?.status === "ready" && next.media_file_id && next.item)
    return posterPlayback(next.media_file_id, next.item.id, route.fullPath, next.position_seconds);
  if ("file_name" in card) return posterPlayback(card.id, card.item_id, route.fullPath, card.user_view?.resume_active ? card.user_view.position_seconds : 0);
  if (!id.value || card.availability !== "available" || !card.playable_file_id || isPlaybackContainer(card)) return;
  return posterPlayback(card.playable_file_id, card.id, route.fullPath, card.position_seconds);
});
const action = computed(() => {
  if ("file_name" in props.card) return props.card.user_view?.resume_active ? "mediaDetail.resume" : "mediaDetail.play";
  return playbackLabel(props.card, continuation.value?.item ?? props.card);
});
</script>

<template>
  <section class="catalogue-preview relative isolate mb-6 flex items-center overflow-hidden rounded-xl bg-background" :aria-label="title">
    <img v-if="image" :key="image" :src="image" alt="" class="absolute inset-y-0 right-0 -z-20 h-full w-[62%] object-cover object-[50%_35%] motion-safe:animate-[preview-fade_240ms_ease-out]" />
    <div class="absolute inset-0 -z-10 bg-linear-to-r from-background from-38% via-background/85 via-53% to-transparent"></div>
    <div class="absolute inset-0 -z-10 bg-linear-to-t from-background via-transparent to-background/15"></div>
    <div class="flex max-h-full w-3/5 max-w-3xl flex-col gap-3 py-2">
      <h2 class="line-clamp-2 shrink-0 text-3xl font-bold tracking-tight text-white xl:text-[2.625rem] xl:leading-tight">{{ title }}</h2>
      <p v-if="episode" class="shrink-0 truncate text-base font-semibold text-primary-200">{{ episode }}</p>
      <p v-if="metadata" class="shrink-0 truncate text-sm font-medium whitespace-pre text-slate-300">{{ metadata }}</p>
      <p v-if="detail?.overview || detail?.tagline" class="preview-overview line-clamp-5 text-sm leading-relaxed text-slate-200 xl:text-base">{{ detail.overview || detail.tagline }}</p>
      <div class="flex shrink-0 items-center gap-3">
        <RouterLink v-if="play" :to="play" class="button-primary">
          <svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="currentColor"><path d="M7 4v16l13-8z"/></svg>
          {{ t(action) }}
        </RouterLink>
        <TrailerButton v-if="detail?.trailer" :key="detail.id" labeled :trailer="detail.trailer" :title="title" />
      </div>
    </div>
  </section>
</template>

<style>
@keyframes preview-fade {
    from { opacity: 0; }
}

.catalogue-preview {
    height: clamp(20rem, 39vh, 26rem);
}
@media (min-height: 720px) {
    .catalogue-preview {
        position: sticky;
        top: var(--catalogue-header, 4.5rem);
        z-index: 30;
    }
    html:has(.catalogue-preview) {
        scroll-padding-top: calc(var(--catalogue-header, 4.5rem) + 1.5rem + clamp(20rem, 39vh, 26rem));
    }
}
</style>
