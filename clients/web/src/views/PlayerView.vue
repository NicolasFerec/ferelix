<script setup lang="ts">
import IssueDialog from "@/components/IssueDialog.vue";
import NextEpisodeScreen from "@/components/player/NextEpisodeScreen.vue";

const reporting=ref(false);

import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import { type ItemDetail, items, type MediaFile, media } from "@/api/client";
import CustomVideoPlayer from "@/components/CustomVideoPlayer.vue";
import { usePlaybackCountdown } from "@/composables/usePlaybackCountdown";
import type { PlaybackRestoreState } from "@/composables/usePlayerPlayback";
import { useUser } from "@/composables/useUser";
import { safeReturnTo } from "@/services/authNavigation";
import { backDestination, navigateBack } from "@/services/backNavigation";

import {type BufferedVideo, takeBuffer} from "@/services/playbackBuffer";

const prepared=shallowRef<BufferedVideo>();
const route = useRoute();
const router = useRouter();
const { t } = useI18n();
const { user, loadUser } = useUser();
const mediaFile = ref<MediaFile | null>(null);
const item = ref<ItemDetail | null>(null);
const loading = ref(false);
const error = ref("");
const reload = ref(0);
const playerVersion = ref(0);
const restoredState = ref<PlaybackRestoreState>();
type Continuation = Awaited<ReturnType<typeof items.continuation>>;
const continuation = ref<Continuation | null>(null);
const preview = ref<Continuation | null>(null);
const continuationLoading = ref(false);
const continuationError = ref("");
const navigating = ref(false);
let nextRequest: AbortController | undefined;
let previewRequest: AbortController | undefined;
const countdown = usePlaybackCountdown(() => { void playNext(); });
function playableNext(result: Continuation | null) {
  return result?.status === "ready" && result.item && result.media_file_id ? result : null;
}
const readyNext = computed(() => playableNext(continuation.value));

const episodeDetail = computed(() => {
  const episode = item.value;
  if (episode?.kind !== "episode") return "";
  return [
    episode.season_number != null && t("items.seasonNumber", { number: episode.season_number }),
    episode.episode_number != null && t("items.episodeLabel", { episode: episode.episode_number }),
    episode.series_preview?.title && episode.title,
  ].filter(Boolean).join(" · ");
});

const seasonLocation = computed(() => {
  const source = continuation.value?.item ?? item.value;
  const seriesId = source?.series_id ?? item.value?.series_id;
  const seasonId = source?.parent_id ?? item.value?.parent_id;
  if (seriesId) return {name:"item-detail",params:{id:seriesId},query:seasonId ? {season:String(seasonId)} : {}};
  return seasonId ? {name:"item-detail",params:{id:seasonId}} : null;
});
function numberQueryValue(value: unknown): number | undefined {
  const rawValue = Array.isArray(value) ? value[0] : value;
  if (typeof rawValue !== "string") return undefined;
  const parsed = Number(rawValue);
  return Number.isFinite(parsed) ? parsed : undefined;
}
function positiveQuery(value: unknown): number | undefined {
  const parsed = numberQueryValue(value);
  return parsed !== undefined && Number.isInteger(parsed) && parsed > 0 ? parsed : undefined;
}
function restorePlayer(state:PlaybackRestoreState) {
  cancelContinuation();
  restoredState.value=state;
  playerVersion.value++;
}
function cancelContinuation() {
  nextRequest?.abort();
  countdown.cancel();
  continuation.value = null;
  continuationError.value = "";
  continuationLoading.value = false;
}
watch(() => [route.params.id, route.query.item, reload.value], async (_, __, onCleanup) => {
  const controller = new AbortController();
  onCleanup(() => { controller.abort(); previewRequest?.abort(); });
  cancelContinuation();
  reporting.value = false;
  restoredState.value=undefined;
  mediaFile.value = null;
  item.value = null;
  preview.value = null;
  loading.value = true;
  error.value = "";
  navigating.value = false;
  try {
    const itemId = positiveQuery(route.query.item);
    const id=Number(route.params.id);
    const hot=takeBuffer(id,itemId,numberQueryValue(route.query.position),{
      audio:numberQueryValue(route.query.audio),video:numberQueryValue(route.query.video),subtitle:numberQueryValue(route.query.subtitle)
    });
    prepared.value=hot;
    const file=hot ? Promise.resolve(hot.file) : media.getMediaFile(id,controller.signal);
    const detail = hot ? hot.detail : itemId ? items.get(itemId, controller.signal) : file.then(result => {
      controller.signal.throwIfAborted();
      return result.item_id ? items.get(result.item_id, controller.signal) : items.forFile(result.id, controller.signal);
    });
    const [result, resolved] = await Promise.all([file, detail]);
    controller.signal.throwIfAborted();
    item.value = resolved;
    mediaFile.value = result;
    // The toolbar preview never starts autoplay. Refresh availability at the actual end.
    if (resolved?.kind === "episode") {
      previewRequest = new AbortController();
      const { signal } = previewRequest;
      void items.continuation(resolved.id, "next", signal).then(result => {
        if (!signal.aborted) preview.value = playableNext(result);
      }).catch(() => { /* Optional shortcut. The end screen can retry. */ });
    }
  } catch {
    if (!controller.signal.aborted) error.value = t("player.error");
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}, { immediate: true });

async function handleEnded() {
  if (item.value?.kind !== "episode" || navigating.value) return;
  cancelContinuation();
  const controller = new AbortController();
  previewRequest?.abort();
  nextRequest = controller;
  const itemId = item.value.id;
  continuationLoading.value = true;
  try {
    const result = await items.continuation(itemId, "next", controller.signal);
    controller.signal.throwIfAborted();
    continuation.value = result;
    preview.value = playableNext(result);
    if (result.status === "ready" && result.item && result.media_file_id && user.value?.autoplay_next_episode === true) countdown.start();
  } catch {
    if (!controller.signal.aborted) continuationError.value = t("items.continuationFailed");
  } finally {
    if (!controller.signal.aborted) continuationLoading.value = false;
  }
}
async function playNext(target = readyNext.value) {
  const from = item.value?.id;
  if (!target?.item || !target.media_file_id || !from || navigating.value) return;
  navigating.value = true;
  countdown.cancel();
  try {
    await router.replace({ name: "player", params: { id: target.media_file_id }, query: {
      item: String(target.item.id), position: String(target.position_seconds), continuationFrom: String(from), returnTo: safeReturnTo(route.query.returnTo),
    } });
  } finally { navigating.value = false; }
}
function handleClose() {
  cancelContinuation();
  navigateBack(router, backDestination(route, router.options.history.state.back));
}
function handleEscape(event: KeyboardEvent) {
  if (event.key === "Escape") handleClose();
}
onMounted(() => { if (!user.value) void loadUser(); window.addEventListener("keydown", handleEscape); });
onUnmounted(() => { cancelContinuation(); window.removeEventListener("keydown", handleEscape); });
</script>

<template>
  <div class="player-view fixed inset-0 z-50 bg-black">
    <CustomVideoPlayer v-if="mediaFile" :prepared="restoredState ? undefined : prepared" :showing-next="!!readyNext" :next-file="preview?.media_file_id ?? undefined" :next-position="preview?.position_seconds ?? 0" :key="`${mediaFile.id}/${item?.id}/${playerVersion}`" :restore-state="restoredState" :media-file="mediaFile"
      :item-id="item?.id" :initial-position-seconds="numberQueryValue(route.query.position)" :continuation-from-item-id="positiveQuery(route.query.continuationFrom)"
      :initial-video-stream-index="numberQueryValue(route.query.video)" :initial-audio-stream-index="numberQueryValue(route.query.audio)"
      :initial-subtitle-stream-index="numberQueryValue(route.query.subtitle)" @close="handleClose" @ended="handleEnded" @activity="cancelContinuation" @restore="restorePlayer">
      <template #transport>
        <button v-if="preview && !continuation && !continuationLoading && !continuationError" type="button"
          class="grid size-10 shrink-0 place-items-center rounded-sm text-white hover:bg-white/15 focus-visible:outline-2 focus-visible:outline-primary-400"
          :aria-label="t('items.nextEpisode')" :title="[t('items.nextEpisode'), preview.item?.title].filter(Boolean).join(' · ')"
          :disabled="navigating" @click="playNext(preview)">
          <svg aria-hidden="true" class="size-6" fill="currentColor" viewBox="0 0 24 24"><path d="M5 5v14l11-7zM17 5h3v14h-3z"/></svg>
        </button>
      </template>
      <template #heading>
        <h1 class="truncate text-lg font-semibold sm:text-2xl">{{ item?.series_preview?.title || item?.title || mediaFile.file_name }}</h1>
        <p v-if="episodeDetail" class="mt-1 truncate text-sm text-gray-200 sm:text-base">{{ episodeDetail }}</p>
      </template>
      <template #overlay>
        <NextEpisodeScreen v-if="readyNext?.item"
          :episode="readyNext.item" :series="item?.series_preview?.title"
          :backdrop="item?.backdrop_url" :season="seasonLocation" :busy="navigating"
          :seconds="countdown.active.value ? countdown.remaining.value : null"
          @play="playNext()" @cancel="cancelContinuation" @close="handleClose" />
        <div v-else-if="continuationLoading" role="status" class="pointer-events-none absolute inset-0 z-50 grid place-items-center">
          <span class="sr-only">{{ t("common.loading") }}</span>
          <span class="size-9 animate-spin rounded-full border-3 border-white/25 border-t-blue-400" />
        </div>
        <section v-else-if="continuation || continuationError" :aria-label="t('items.nextEpisode')" class="absolute inset-x-5 bottom-28 z-50 ml-auto max-w-md rounded-xl bg-surface/95 p-5 shadow-xl sm:right-8">
          <p v-if="continuationError" role="alert" class="text-sm text-red-200">{{ continuationError }}</p>
          <p v-else-if="continuation" class="text-sm text-muted">
            {{ t(`items.continuation.${continuation.status}`) }}<span v-if="continuation.item"> · {{ continuation.item.title }}</span>
          </p>
          <div class="mt-4 flex gap-3">
            <button v-if="continuationError" type="button" class="button-secondary" @click="handleEnded">{{ t('common.retry') }}</button>
            <button type="button" class="button-secondary" @click="cancelContinuation">{{ t('items.dismissContinuation') }}</button>
          </div>
          <RouterLink v-if="seasonLocation" :to="seasonLocation" class="mt-5 inline-flex text-sm text-primary-300">{{ $t('items.openSeason') }} →</RouterLink>
        </section>
      </template>
    </CustomVideoPlayer>
    <div v-else-if="loading" role="status" class="flex h-full items-center justify-center text-white"><p>{{ $t('player.loading') }}</p></div>
    <div v-else-if="error" role="alert" class="flex h-full flex-col items-center justify-center gap-5 p-6 text-white">
      <button type="button" v-if="positiveQuery(route.query.item)" class="button-secondary" @click="reporting=true">{{$t("community.report")}}</button>
      <IssueDialog v-if="reporting" :item-id="Number(route.query.item)" :file-id="Number(route.params.id)" :error="error" @close="reporting=false" />
      <p>{{ error }}</p><div class="flex gap-3"><button type="button" class="button-primary" @click="reload++">{{ $t('player.retry') }}</button><button type="button" class="button-secondary" @click="handleClose">{{ $t('player.close') }}</button></div>
    </div>
  </div>
</template>
