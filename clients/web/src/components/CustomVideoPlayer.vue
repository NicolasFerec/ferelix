<script setup lang="ts">
import VideoSurface from "@/components/player/VideoSurface.vue";
import IssueDialog from "./IssueDialog.vue";
import Notices from "./Notices.vue";
import PlayerSkip from "./player/PlayerSkip.vue";

const reporting=ref<number>();

import { computed, onMounted, onUnmounted, ref, useId, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { usePlayerGamma } from "@/composables/usePlayerGamma";
import { type PlaybackRestoreState, type PlayerProps, usePlayerPlayback } from "@/composables/usePlayerPlayback";
import { useSeekBurst } from "@/composables/useSeekBurst";
import PlayerInfoPanel from "./PlayerInfoPanel.vue";
import PlayerControls from "./player/PlayerControls.vue";
import PlayerStatusOverlays from "./player/PlayerStatusOverlays.vue";

const props = defineProps<PlayerProps & { showingNext?: boolean; nextFile?: number; nextPosition?: number }>();
const emit = defineEmits<{ close: []; ended: []; activity: []; restore: [state: PlaybackRestoreState] }>();
const { t } = useI18n();
const videoElement = ref<HTMLVideoElement | null>(null);
const volume = ref(props.restoreState?.volume ?? 1);
const isMuted = ref(props.restoreState?.muted ?? false);
const { setNativeGamma, skipInfo, playbackSessionId,togglePlay, canRetry, videoSrc, currentJobId, isPlaying, currentTime, duration, isLoading, loadingMessage, errorMessage, audioTracks, subtitleTracks, progressPercent, displayCurrentTime, bufferedPercentages, selectedResolutionLabel, selectedVideoTrack, isHdrVideo, playbackInfo, mediaInfo, codecInfo, transcodeReasons, selectedAudioTrack, selectedSubtitleTrack, selectedResolution, availableResolutions, isHlsPlayback, initializePlayback, applyInitialTrackSelection, selectAudioTrack, selectSubtitleTrack, selectResolution, seek, absolutePosition, onLoadedMetadata, onTimeUpdate, onProgress, onPlay, onEnded, onPause, onError, onCanPlay, onWaiting, onPlaying } = usePlayerPlayback(props, videoElement, volume, isMuted, showControls, { onSuspend: suspendControls, onRestore: state => emit("restore", state) });

import { preloadWindow, usePlaybackPreload } from "@/composables/usePlaybackPreload";

const approachingEnd = computed(() => {
  const credits = skipInfo.value?.MediaSegments?.find(segment => segment.kind === "credits");
  return preloadWindow(displayCurrentTime.value, duration.value, credits ? credits.start_ms / 1000 : undefined);
});
usePlaybackPreload(() => props.nextFile && approachingEnd.value ? {
  id: props.nextFile, position: props.nextPosition ?? 0,
} : undefined);

const { gamma, gammaProfile, setGamma } = usePlayerGamma(isHdrVideo);
watch(gamma, value => setNativeGamma(value), { immediate: true });
const filterId = useId();
const controlsVisible = ref(true);

const feedback = ref<"pause" | "forward" | "rewind" | null>(null);
const feedbackDistance = ref(0);
const { target: seekPreview, step, cancel: cancelSeek } = useSeekBurst(seek);
watch([errorMessage, () => props.mediaFile.id, () => props.itemId], cancelSeek);
let feedbackTimeout: ReturnType<typeof setTimeout> | undefined;
function indicate(action: NonNullable<typeof feedback.value>, distance = 0) {
  feedbackDistance.value = Math.round(distance);
  showControls();
  feedback.value = action;
  clearTimeout(feedbackTimeout);
  feedbackTimeout = setTimeout(() => { feedback.value = null; }, 750);
}

function jump(delta: number) {
  if (!(duration.value > 0) || errorMessage.value) return;
  playbackActivity();
  const distance = step(absolutePosition(), duration.value, delta);
  if (distance) indicate(distance > 0 ? "forward" : "rewind", distance);
  else {
    feedback.value = null;
    showControls();
  }
}

function seekWithFeedback(target: number) {
  playbackActivity();
  const current = seekPreview.value ?? absolutePosition();
  cancelSeek();
  const bounded = Math.max(0, Math.min(duration.value, target));
  if (bounded !== current) indicate(bounded > current ? "forward" : "rewind");
  else showControls();
  seek(target);
}

// isPlaying represents the user's intent, including while a stream is buffering.
watch(isPlaying, playing => {
  if (!playing && !videoElement.value?.ended && !errorMessage.value) indicate("pause");
  else if (feedback.value === "pause") feedback.value = null;
});

const controlsTimeout = ref<ReturnType<typeof setTimeout> | null>(null);

const isFullscreen = ref(false);

const hoverTime = ref<number | null>(null);

type PlayerMenu = "audio" | "subtitle" | "resolution" | "image";
const skipButton = useTemplateRef("skipButton");
const activeMenu = ref<PlayerMenu | null>(null);

const showInfoPanel = ref(false);

const hoverPercent = computed(() => {
  if (duration.value === 0 || hoverTime.value === null) return 0;
  return (hoverTime.value / duration.value) * 100;
});

onMounted(async () => {
  const savedVolume = localStorage.getItem("videoPlayerVolume");
  if (savedVolume !== null && props.restoreState?.volume === undefined) {
    const parsed = Number.parseFloat(savedVolume);
    if (Number.isFinite(parsed)) volume.value = Math.max(0, Math.min(1, parsed));
  }

  // Load info panel visibility state
  const savedInfoPanelState = localStorage.getItem("playerInfoPanelVisible");
  if (savedInfoPanelState !== null) {
    showInfoPanel.value = savedInfoPanelState === "true";
  }

  // Initialize duration from media file metadata
  if (props.mediaFile?.duration) {
    duration.value = props.mediaFile.duration;
  }

  // Ensure controls are visible initially
  controlsVisible.value = true;

  // Add click outside handler to close menus
  document.addEventListener('click', closeAllMenus);

  handleFullscreenChange();
  setupFullscreenListeners();
  setupKeyboardShortcuts();

  // Initialize playback
  applyInitialTrackSelection();
  await initializePlayback();
});

onUnmounted(() => {
  clearTimeout(feedbackTimeout);
  cancelVideoClick();
  if (controlsTimeout.value) {
    clearTimeout(controlsTimeout.value);
  }
  removeFullscreenListeners();
  window.removeEventListener("keydown", handleKeyDown);
  document.removeEventListener('click', closeAllMenus);
});

function closeAllMenus() {
  if (!activeMenu.value) return;
  activeMenu.value = null;
  showControls();
}

let videoClickTimer: ReturnType<typeof setTimeout> | undefined;

function cancelVideoClick() {
  clearTimeout(videoClickTimer);
  videoClickTimer = undefined;
}

function handleVideoClick() {
  if (activeMenu.value) {
    closeAllMenus();
    return;
  }
  // Wait for the second click before committing a play/pause change.
  cancelVideoClick();
  videoClickTimer = setTimeout(() => {
    videoClickTimer = undefined;
    playbackActivity();
    togglePlay();
  }, 300);
}

function handleVideoDoubleClick() {
  cancelVideoClick();
  toggleFullscreen();
}

function toggleMenu(menu: PlayerMenu) {
  activeMenu.value = activeMenu.value === menu ? null : menu;
  showControls();
}

function showControls() {
  controlsVisible.value = true;
  if (controlsTimeout.value) {
    clearTimeout(controlsTimeout.value);
  }
  // Don't auto-hide controls during loading or when not playing
  if (!isLoading.value && isPlaying.value) {
    controlsTimeout.value = setTimeout(() => {
      if (!isPlaying.value || isLoading.value || activeMenu.value) return;
      controlsVisible.value = false;
    }, 3000);
  }
}

function hideControls() {
  if (controlsTimeout.value) {
    clearTimeout(controlsTimeout.value);
  }
  // Don't hide controls during loading or if any menus are open
  if (isPlaying.value && !isLoading.value && !activeMenu.value) {
    controlsVisible.value = false;
  }
}


function setVolume(e: Event) {
  const target = e.target as HTMLInputElement;
  volume.value = parseFloat(target.value);
  if (videoElement.value) {
    videoElement.value.volume = volume.value;
    videoElement.value.muted = false;
    isMuted.value = false;
  }
  localStorage.setItem("videoPlayerVolume", volume.value.toString());
}

function toggleMute() {
  if (!videoElement.value) return;
  isMuted.value = !isMuted.value;
  videoElement.value.muted = isMuted.value;
}

function toggleFullscreen() {
  const container = videoElement.value?.closest(".player-view") ?? videoElement.value?.closest(".custom-video-player");
  if (!container) return;

  if (!document.fullscreenElement) {
    container.requestFullscreen().catch((err) => {
      console.error("Error attempting to enable fullscreen:", err);
    });
  } else {
    document.exitFullscreen();
  }
}

function setupFullscreenListeners() {
  document.addEventListener("fullscreenchange", handleFullscreenChange);
  document.addEventListener("webkitfullscreenchange", handleFullscreenChange);
}

function removeFullscreenListeners() {
  document.removeEventListener("fullscreenchange", handleFullscreenChange);
  document.removeEventListener("webkitfullscreenchange", handleFullscreenChange);
}

function handleFullscreenChange() {
  isFullscreen.value = !!document.fullscreenElement;
}

function setupKeyboardShortcuts() {
  window.addEventListener("keydown", handleKeyDown);
}

function suspendControls() {
  cancelSeek();
  if (controlsTimeout.value) clearTimeout(controlsTimeout.value);
  activeMenu.value = null;
  playbackActivity();
}
let activityRevision = 0;
function playbackActivity() { cancelVideoClick(); activityRevision++; emit("activity"); }
async function handleEnded() {
  if (seekPreview.value !== null && seekPreview.value < duration.value) return;
  cancelSeek();
  const revision = activityRevision;
  if (await onEnded() && revision === activityRevision) emit("ended");
}

function handleKeyDown(e: KeyboardEvent) {
  if(reporting.value!=null)return;
  if (!videoElement.value) return;
  if (e.target instanceof Element && e.target.closest("button, input, select, textarea, [contenteditable=true]")) return;

  switch (e.key) {
    case "Enter":
      if (e.defaultPrevented || e.isComposing || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey ||
          activeMenu.value || props.showingNext || errorMessage.value ||
          (e.target instanceof Element && e.target.closest("a[href], [role=button]"))) return;
      e.preventDefault();
      if (e.repeat) return;
      playbackActivity();
      if (skipButton.value?.visible) skipButton.value.activate();
      else togglePlay();
      break;
    case " ":
      playbackActivity();
      e.preventDefault();
      togglePlay();
      break;
    case "ArrowLeft":
      e.preventDefault();
      jump(-10);
      break;
    case "ArrowRight":
      e.preventDefault();
      jump(10);
      break;
    case "ArrowUp":
      e.preventDefault();
      volume.value = Math.min(1, volume.value + 0.1);
      if (videoElement.value) videoElement.value.volume = volume.value;
      break;
    case "ArrowDown":
      e.preventDefault();
      volume.value = Math.max(0, volume.value - 0.1);
      if (videoElement.value) videoElement.value.volume = volume.value;
      break;
    case "m":
    case "M":
      e.preventDefault();
      toggleMute();
      break;
    case "f":
    case "F":
      e.preventDefault();
      toggleFullscreen();
      break;
  }
}

function onVolumeChange() {
  if (videoElement.value) {
    volume.value = videoElement.value.volume;
    isMuted.value = videoElement.value.muted;
  }
}

function toggleInfoPanel() {
  showInfoPanel.value = !showInfoPanel.value;
  localStorage.setItem("playerInfoPanelVisible", showInfoPanel.value.toString());
}
</script>

<template>
  <section
    :aria-label="t('player.info.title')"
    class="custom-video-player relative w-full h-full flex items-center justify-center bg-black"
    @mousemove="showControls"
    @mouseleave="hideControls"
    @focusin="showControls"
  >
    <svg v-if="gamma !== 1" aria-hidden="true" width="0" height="0" class="absolute pointer-events-none">
      <defs>
        <filter :id="filterId" color-interpolation-filters="sRGB" x="0" y="0" width="100%" height="100%">
          <feComponentTransfer>
            <feFuncR type="gamma" :exponent="gamma" />
            <feFuncG type="gamma" :exponent="gamma" />
            <feFuncB type="gamma" :exponent="gamma" />
          </feComponentTransfer>
        </filter>
      </defs>
    </svg>
    <VideoSurface :prepared="props.prepared"
      :style="gamma === 1 ? undefined : { filter: `url(#${filterId})` }"
      @element="videoElement=$event"
      :src="videoSrc || undefined"
      class="w-full h-full object-contain"
      playsinline
      preload="auto"
      crossorigin="anonymous"
      @click="handleVideoClick"
      @dblclick.prevent="handleVideoDoubleClick"
      @loadedmetadata="onLoadedMetadata"
      @timeupdate="onTimeUpdate"
      @progress="onProgress"
      @play="playbackActivity(); onPlay()"
      @seeking="playbackActivity()"
      @ended="handleEnded"
      @native-close="$emit('close')"
      @pause="onPause"
      @volumechange="onVolumeChange"
      @error="playbackActivity(); onError($event)"
      @canplay="onCanPlay"
      @waiting="onWaiting"
      @playing="onPlaying"
    />

    <PlayerSkip ref="skipButton" :key="mediaFile.id" :info="skipInfo" :duration="duration" :position="displayCurrentTime" :playing="isPlaying"
      :hidden="!!(isLoading || errorMessage || activeMenu || showingNext || reporting != null || seekPreview != null)"
      @seek="cancelSeek(); seek($event)" />
    <Notices player />
    <IssueDialog v-if="reporting!=null && (itemId||mediaFile.item_id)" :item-id="itemId||mediaFile.item_id||0" :file-id="mediaFile.id" :session="playbackSessionId" :error="errorMessage" :position="reporting" :audio="selectedAudioTrack?.stream_index" :subtitle="selectedSubtitleTrack?.stream_index" @close="reporting=undefined" />
    <button type="button" v-if="errorMessage && (itemId||mediaFile.item_id)" class="button-secondary absolute top-5 left-5 z-50" @click="reporting=absolutePosition()">{{t("community.report")}}</button>
    <PlayerStatusOverlays
      :can-retry="canRetry"
      :is-loading="isLoading"
      :loading-message="loadingMessage"
      :error-message="errorMessage"
      @retry="playbackActivity(); initializePlayback()"
      @close="$emit('close')"
    />

    <Transition leave-active-class="transition-opacity duration-150 motion-reduce:transition-none" leave-to-class="opacity-0">
      <div v-if="feedback && !errorMessage" :key="feedback" aria-hidden="true" :data-feedback="feedback"
        class="pointer-events-none absolute flex size-16 flex-col items-center justify-center rounded-full bg-black/70 text-white sm:size-20"
        :class="{ 'left-[20%]': feedback === 'rewind', 'right-[20%]': feedback === 'forward' }">
        <svg aria-hidden="true" class="size-7 sm:size-9" fill="currentColor" viewBox="0 0 24 24" :class="{ 'rotate-180': feedback === 'rewind' }">
          <path v-if="feedback === 'pause'" d="M6 4h4v16H6zM14 4h4v16h-4z"/>
          <path v-else d="M2 5v14l10-7zM12 5v14l10-7z"/>
        </svg>
        <span v-if="feedbackDistance" class="text-xs font-semibold tabular-nums sm:text-sm">
          {{ t("player.seekDistance", { seconds: feedbackDistance > 0 ? `+${feedbackDistance}` : feedbackDistance }) }}
        </span>
      </div>
    </Transition>
    <PlayerControls
      :visible="controlsVisible && !errorMessage && !showingNext"
      :is-playing="isPlaying"
      :display-current-time="seekPreview ?? displayCurrentTime"
      :duration="duration"
      :volume="volume"
      :is-muted="isMuted"
      :is-fullscreen="isFullscreen"
      :progress-percent="seekPreview !== null && duration > 0 ? seekPreview / duration * 100 : progressPercent"
      :hover-time="hoverTime"
      :hover-percent="hoverPercent"
      :buffered-percentages="bufferedPercentages"
      :audio-tracks="audioTracks"
      :subtitle-tracks="subtitleTracks"
      :available-resolutions="availableResolutions"
      :selected-audio-track="selectedAudioTrack"
      :selected-subtitle-track="selectedSubtitleTrack"
      :selected-resolution="selectedResolution"
      :video-technologies="selectedVideoTrack?.technologies"
      :selected-resolution-label="selectedResolutionLabel"
      :show-audio-menu="activeMenu === 'audio'"
      :show-subtitle-menu="activeMenu === 'subtitle'"
      :show-resolution-menu="activeMenu === 'resolution'"
      :show-image-menu="activeMenu === 'image'"
      :gamma="gamma"
      :gamma-profile="gammaProfile"
      @toggle-image-menu="toggleMenu('image')"
      @set-gamma="setGamma"
      @toggle-play="playbackActivity(); togglePlay()"
      @seek="seekWithFeedback"
      @progress-hover="hoverTime = $event"
      @clear-hover="hoverTime = null"
      @set-volume="setVolume"
      @toggle-mute="toggleMute"
      @toggle-audio-menu="toggleMenu('audio')"
      @select-audio-track="cancelSeek(); playbackActivity(); closeAllMenus(); selectAudioTrack($event)"
      @toggle-subtitle-menu="toggleMenu('subtitle')"
      @select-subtitle-track="cancelSeek(); playbackActivity(); closeAllMenus(); selectSubtitleTrack($event)"
      @toggle-resolution-menu="toggleMenu('resolution')"
      @select-resolution="cancelSeek(); playbackActivity(); closeAllMenus(); selectResolution($event)"
      @toggle-info-panel="toggleInfoPanel"
      @toggle-fullscreen="toggleFullscreen"
      @close="$emit('close')"
    >
      <template #transport><slot name="transport" /></template>
      <template #heading><slot name="heading" /><button type="button" v-if="itemId||mediaFile.item_id" class="pointer-events-auto text-sm text-gray-300 hover:text-white" @click.stop="reporting=absolutePosition()">⚑ {{t("community.report")}}</button></template>
    </PlayerControls>

    <!-- Player Info Panel -->
    <PlayerInfoPanel
      :is-visible="showInfoPanel"
      :playback-info="playbackInfo"
      :media-info="mediaInfo"
      :codec-info="codecInfo"
      :transcode-reasons="transcodeReasons"
      :current-job-id="currentJobId"
      @toggle="toggleInfoPanel"
    />
    <slot name="overlay" />
  </section>
</template>
