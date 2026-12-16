<script setup lang="ts">
import PosterOverlay from "./PosterOverlay.vue";
import { posterPlayback } from "@/services/posterPlayback";
import AssociationWarning from "./AssociationWarning.vue";
import AnalysisBadge from "./AnalysisBadge.vue";
import type { RouteLocationRaw, Router } from "vue-router";
import { computed, onUnmounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type ItemCard as Card, items } from "@/api/client";
import WatchStateMenu from "@/components/WatchStateMenu.vue";
import { formatReleaseDate } from "@/services/mediaDisplay";

const {locale,t}=useI18n();
const props=defineProps<{item:Card;returnTo?:string; hideWatchActions?: boolean}>();
const needsAssociation = computed(() => props.item.metadata_status === 'needs_identification' && (['movie', 'series'].includes(props.item.kind) || (props.item.kind === 'episode' && (props.item.season_number == null || props.item.episode_number == null))));
const emit=defineEmits<{changed:[]}>();
const failed=ref(false);
watch(() => props.item.poster_url, () => { failed.value = false; });
const poster=computed(()=>failed.value ? null : items.artworkUrl(props.item.poster_url));
const progress=computed(()=>Math.min(100,Math.max(0,props.item.progress_percent || 0)));
const destination=computed(()=>({name:"item-detail",params:{id:String(props.item.id)},query:props.returnTo ? {returnTo:props.returnTo} : {}}));

const container = computed(() => props.item.availability === "available" && ["series", "season"].includes(props.item.kind));
const playback = computed(() => {
  const item = props.item;
  return item.availability === "available" && item.playable_file_id
    ? posterPlayback(item.playable_file_id, item.id, props.returnTo, item.position_seconds)
    : null;
});
const actionLabel = computed(() => {
  const action = container.value ? "items.continue" : props.item.resume_active ? "mediaDetail.resume" : "mediaDetail.play";
  return playback.value || container.value ? `${t(action)} · ${props.item.title}` : detailLabel.value;
});
const detailLabel = computed(() => props.item.watched ? `${props.item.title} · ${t("mediaDetail.watched")}` : props.item.title);
const pending = ref(false);
let request: AbortController | undefined;
function cancelContinuation() {
  request?.abort();
  pending.value = false;
}
onUnmounted(cancelContinuation);
watch(() => [props.item.id, props.returnTo], cancelContinuation);
async function continueSeries(router: Router) {
  if (!container.value || pending.value) return;
  const controller = new AbortController();
  request = controller;
  pending.value = true;
  let target: RouteLocationRaw = destination.value;
  try {
    const next = await items.continuation(props.item.id, "continue", controller.signal);
    if (next.status === "ready" && next.item && next.media_file_id) {
      target = posterPlayback(next.media_file_id, next.item.id, props.returnTo, next.position_seconds);
    }
  } catch {
    // The detail page provides the episode selector and continuation diagnostics.
  } finally {
    if (!controller.signal.aborted) {
      pending.value = false;
      void router.push(target);
    }
  }
}
</script>

<template>
  <article class="item-card relative min-w-0">
    <component :is="container ? 'button' : 'RouterLink'"
      v-bind="container ? { type: 'button', disabled: pending } : { to: playback || destination }"
      class="group/poster block w-full rounded-sm" :aria-busy="pending || undefined"
      :aria-label="actionLabel" @click="continueSeries($router)">
      <div class="relative overflow-hidden rounded-sm bg-black" :class="item.kind === 'episode' ? 'aspect-video' : 'aspect-2/3'">
        <img v-if="poster" :src="poster" alt="" width="480" height="720" loading="lazy" decoding="async" class="size-full object-cover" @error="failed=true" />
        <PosterOverlay v-if="playback || container" />
        <span v-if="item.availability !== 'available'" class="absolute left-2 top-2 max-w-[calc(100%-3.5rem)] rounded-sm bg-black/75 px-2 py-1 text-xs text-gray-200">{{ $t(`items.availability.${item.availability}`) }}</span>
        <span v-if="item.watched" role="img" :aria-label="$t('mediaDetail.watched')" :class="needsAssociation ? 'right-12' : 'right-2'" class="absolute top-2 flex size-6 items-center justify-center rounded-full bg-black/70 text-gray-100"><svg aria-hidden="true" class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="m5 12 4 4L19 6" /></svg></span>
        <AnalysisBadge :item-id="item.id" :file-id="item.playable_file_id" />
        <div v-if="progress>0 && item.resume_active" role="progressbar" :aria-label="$t('mediaDetail.progress')" :aria-valuenow="Math.round(progress)" :aria-valuemin="0" :aria-valuemax="100" class="absolute inset-x-0 bottom-0 h-1.5 bg-black/30"><div class="h-full min-w-0.5 bg-white/45" :style="{width:`${progress}%`}"></div></div>
      </div>
      </component>
    <RouterLink :to="destination" class="group/title mt-3 block min-w-0 rounded-sm" :aria-label="detailLabel">
      <h3 class="group-hover/title:underline group-focus-visible/title:underline underline-offset-4 truncate text-sm font-semibold" :title="item.title" :class="{ 'pr-10': !hideWatchActions }">{{ item.title }}</h3>
      <p class="mt-1 text-xs text-muted" :class="{ 'pr-10': !hideWatchActions }"><template v-if="item.kind==='episode'">{{ $t('items.episodeNumber',{season:item.season_number ?? '?',episode:item.episode_number ?? '?'}) }}</template><template v-else>{{ item.year || $t(`items.kind.${item.kind}`) }}</template></p>
      <time v-if="item.kind==='episode' && item.release_date" :datetime="item.release_date" class="mt-1 block text-xs text-muted" :class="{ 'pr-10': !hideWatchActions }">{{ formatReleaseDate(item.release_date,locale) }}</time>
    </RouterLink>
    <AssociationWarning v-if="needsAssociation" :key="item.id" :item-id="item.id" @changed="emit('changed')" />
    <div v-if="!hideWatchActions" class="absolute bottom-0 right-0"><WatchStateMenu :item-id="item.id" :kind="item.kind" :watched="item.watched" :state-revision="item.state_revision" @changed="emit('changed')" /></div>
  </article>
</template>
