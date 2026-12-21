<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import type { RouteLocationRaw } from "vue-router";
import { items } from "@/api/client";

type Episode = NonNullable<Awaited<ReturnType<typeof items.continuation>>["item"]>;
const props = defineProps<{
  episode: Episode;
  series?: string | null;
  backdrop?: string | null;
  season: RouteLocationRaw | null;
  seconds: number | null;
  busy: boolean;
}>();
defineEmits<{ play: []; cancel: []; close: [] }>();
const { t } = useI18n();
const failed = ref(false);
const image = computed(() => items.artworkUrl(props.episode.poster_url || props.backdrop));
const details = computed(() => [
  props.series,
  props.episode.season_number != null && t("items.seasonNumber", { number: props.episode.season_number }),
  props.episode.episode_number != null && t("items.episodeLabel", { episode: props.episode.episode_number }),
].filter(Boolean).join(" · "));
</script>

<template>
  <section :aria-label="t('items.nextEpisode')" class="absolute inset-0 z-50 isolate bg-[#090e18] text-white">
    <img v-if="image && !failed" :src="image" alt="" class="absolute inset-0 -z-20 size-full object-cover" @error="failed = true" />
    <div class="shade absolute inset-0 -z-10" />
    <div class="h-full overflow-auto">
      <div class="flex min-h-full flex-col items-start justify-center px-[7vw] py-10 portrait:justify-end portrait:pb-[9vh]">
        <p class="flex items-center gap-3 text-xs font-bold uppercase tracking-[.16em] text-blue-200 sm:text-sm">
          <span class="h-0.5 w-9 bg-blue-500" />{{ t("items.nextEpisode") }}
        </p>
        <p v-if="details" class="mt-[clamp(12px,3vh,32px)] max-w-full truncate text-sm text-gray-200 sm:text-lg">{{ details }}</p>
        <h2 class="mt-1 line-clamp-2 max-w-full text-[clamp(1.875rem,4.6vw,5rem)] leading-tight font-bold tracking-tight break-words landscape:max-w-[65vw]">{{ episode.title }}</h2>
        <div class="mt-[clamp(16px,4vh,40px)] flex flex-wrap items-center gap-3">
          <button type="button" class="button-primary" :disabled="busy" @click="$emit('play')">
            <svg aria-hidden="true" class="size-5" fill="currentColor" viewBox="0 0 24 24"><path d="M6 4v16l14-8z" /></svg>
            {{ t("items.playNext") }}
          </button>
          <button type="button" class="button-secondary" @click="$emit('cancel')">{{ t("common.cancel") }}</button>
          <RouterLink v-if="season" :to="season" class="px-2 py-2 text-sm font-medium text-gray-200 hover:text-white" @click="$emit('cancel')">{{ t("items.openSeason") }} →</RouterLink>
        </div>
        <p v-if="seconds !== null" role="timer" class="mt-5 flex items-center gap-3 text-sm text-gray-200 tabular-nums">
          <svg aria-hidden="true" class="size-5 -rotate-90" viewBox="0 0 24 24" fill="none" stroke-width="3">
            <circle cx="12" cy="12" r="10" stroke="#ffffff40" />
            <circle cx="12" cy="12" r="10" pathLength="10" stroke="#60a5fa" :stroke-dasharray="seconds + ' 10'" />
          </svg>
          {{ t("items.nextCountdown", { seconds }) }}
        </p>
      </div>
    </div>
    <button type="button" class="absolute top-3 right-3 grid size-11 place-items-center rounded-full bg-black/50 hover:bg-black/80" :aria-label="t('player.close')" @click="$emit('close')">
      <svg aria-hidden="true" class="size-6" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="m6 6 12 12M6 18 18 6" /></svg>
    </button>
  </section>
</template>

<style scoped>
.shade {
  background: linear-gradient(90deg, #080d17fa, #080d17c9 42%, #080d1752 68%, #080d170f),
              linear-gradient(0deg, #080d1766, transparent 55%);
}
@media (orientation: portrait) {
  .shade { background: linear-gradient(0deg, #080d17 10%, #080d17e6 42%, #080d1726 95%); }
}
</style>
