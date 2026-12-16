<script setup lang="ts">
import PosterOverlay from "./PosterOverlay.vue";
import { posterPlayback } from "@/services/posterPlayback";
import AssociationWarning from "./AssociationWarning.vue";
import AnalysisBadge from "./AnalysisBadge.vue";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { items, type MediaCardInfo } from "@/api/client";
import { getMediaTitleInfo } from "@/services/mediaDisplay";
import WatchStateMenu from "./WatchStateMenu.vue";

const props = defineProps<{ mediaFile: MediaCardInfo; returnTo?: string; sourceLibraryId?: number | string | null; hideWatchActions?: boolean }>();
const needsAssociation = computed(() => props.mediaFile.item_id && props.mediaFile.metadata_status === 'needs_identification' && (props.mediaFile.item_kind === 'movie' || props.mediaFile.item_kind === 'episode'));
const emit=defineEmits<{changed:[]}>();
const { t } = useI18n();
const thumbnailFailed = ref(false);
const poster = computed(() => thumbnailFailed.value ? null : items.artworkUrl(props.mediaFile.poster_url));
watch(() => props.mediaFile.poster_url, () => { thumbnailFailed.value = false; });
const displayInfo = computed(() => props.mediaFile.title ? {title:props.mediaFile.title,year:props.mediaFile.year} : getMediaTitleInfo(props.mediaFile.file_name));
const destination = computed(() => ({ name: props.mediaFile.item_id ? "item-detail" : "media-detail", params: { id: String(props.mediaFile.item_id || props.mediaFile.id) }, query: {...(props.sourceLibraryId ? { libraryId: String(props.sourceLibraryId) } : {}), ...(props.returnTo ? {returnTo:props.returnTo} : {})} }));
const progress = computed(() => {
  const view = props.mediaFile.user_view;
  const duration = view?.duration_seconds || props.mediaFile.duration;
  if (!view || !duration || view.resume_active === false) return 0;
  return Math.min(100, Math.max(0, 100 * view.position_seconds / duration));
});
const durationLabel = computed(() => {
  const minutes = Math.floor((props.mediaFile.duration || 0) / 60);
  return minutes >= 60 ? t("mediaDetail.duration.hoursMinutes", { hours: Math.floor(minutes / 60), minutes: minutes % 60 }) : t("mediaDetail.duration.minutes", { minutes });
});

const playback = computed(() => posterPlayback(props.mediaFile.id, props.mediaFile.item_id, props.returnTo));
</script>

<template>
  <article class="relative min-w-0">
  <div class="media-card group/poster relative min-w-0 rounded-sm">
    <RouterLink :to="destination" :aria-label="(mediaFile.watched ?? mediaFile.user_view?.watched) ? `${displayInfo.title} · ${$t('mediaDetail.watched')}` : displayInfo.title"
      class="relative block overflow-hidden rounded-sm bg-black" :class="mediaFile.item_kind === 'episode' ? 'aspect-video' : 'aspect-2/3'">
      <img v-if="poster" :src="poster" alt="" width="480" height="720" class="size-full object-cover" loading="lazy" decoding="async" @error="thumbnailFailed = true" />
      <span v-if="mediaFile.watched ?? mediaFile.user_view?.watched" role="img" :aria-label="$t('mediaDetail.watched')" :class="needsAssociation ? 'right-12' : 'right-2'" class="absolute top-2 flex size-6 items-center justify-center rounded-full bg-black/70 text-gray-100"><svg aria-hidden="true" class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="m5 12 4 4L19 6" /></svg></span>
      <AnalysisBadge :item-id="mediaFile.item_id" :file-id="mediaFile.id" />
      <div v-if="progress > 0" role="progressbar" :aria-label="$t('mediaDetail.progress')" :aria-valuenow="Math.round(progress)" :aria-valuemin="0" :aria-valuemax="100" class="absolute inset-x-0 bottom-0 h-1.5 bg-black/30">
        <div class="h-full min-w-0.5 bg-white/45" :style="{ width: `${progress}%` }"></div>
      </div>
    </RouterLink>
    <PosterOverlay :to="playback" :label="`${t(progress > 0 ? 'mediaDetail.resume' : 'mediaDetail.play')} · ${displayInfo.title}`" />
  </div>
    <RouterLink :to="destination" class="group/title mt-3 block min-w-0 rounded-sm" :aria-label="(mediaFile.watched ?? mediaFile.user_view?.watched) ? `${displayInfo.title} · ${$t('mediaDetail.watched')}` : displayInfo.title">
      <h3 class="group-hover/title:underline group-focus-visible/title:underline underline-offset-4 truncate text-sm font-semibold text-gray-100" :title="displayInfo.title" :class="{ 'pr-10': mediaFile.item_id && !hideWatchActions }">{{ displayInfo.title }}</h3>
    <p class="mt-1 flex gap-2 text-xs text-muted" :class="{ 'pr-10': mediaFile.item_id && !hideWatchActions }"><span v-if="displayInfo.year">{{ displayInfo.year }}</span><span v-if="displayInfo.year && mediaFile.duration" aria-hidden="true">·</span><span v-if="mediaFile.duration">{{ durationLabel }}</span></p>
  </RouterLink>
    <AssociationWarning v-if="needsAssociation && mediaFile.item_id" :key="mediaFile.item_id" :item-id="mediaFile.item_id" @changed="emit('changed')" />
  <div v-if="mediaFile.item_id && !hideWatchActions" class="absolute bottom-0 right-0"><WatchStateMenu :item-id="mediaFile.item_id" kind="movie" :watched="mediaFile.watched ?? mediaFile.user_view?.watched ?? false" :state-revision="mediaFile.state_revision ?? 0" @changed="emit('changed')" /></div>
  </article>
</template>
