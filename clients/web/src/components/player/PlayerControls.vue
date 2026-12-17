<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import type { GammaProfile } from "@/composables/usePlayerGamma";
import {
  type AudioTrackOption,
  type BufferedPercentage,
  formatTime,
  getAudioTrackLabel,
  getSubtitleTrackLabel,
  type ResolutionOption,
  type SubtitleTrackOption,
} from "@/services/playerUi";
import { requiresSubtitleTranscode } from "@/services/subtitles";
import { audioFlag, subtitleFlag } from "@/services/trackFlags";
import TrackFlag from "../TrackFlag.vue";
import TranscodeWarning from "../TranscodeWarning.vue";
import PlayerImageMenu from "./PlayerImageMenu.vue";
import TrackIcon from "./TrackIcon.vue";

const props = withDefaults(defineProps<{
  visible: boolean;
  external?: boolean;
  allowEarlySeek?: boolean;
  isPlaying: boolean;
  displayCurrentTime: number;
  duration: number;
  volume: number;
  isMuted: boolean;
  isFullscreen: boolean;
  progressPercent: number;
  hoverTime: number | null;
  hoverPercent: number;
  bufferedPercentages: BufferedPercentage[];
  audioTracks?: AudioTrackOption[];
  subtitleTracks?: SubtitleTrackOption[];
  availableResolutions?: ResolutionOption[];
  selectedAudioTrack?: AudioTrackOption | null;
  selectedSubtitleTrack?: SubtitleTrackOption | null;
  selectedResolution?: ResolutionOption | null;
  selectedResolutionLabel?: string;
  showAudioMenu?: boolean;
  showSubtitleMenu?: boolean;
  showResolutionMenu?: boolean;
  showImageMenu?: boolean;
  gamma?: number;
  gammaProfile?: GammaProfile;
}>(), {
  audioTracks: () => [],
  subtitleTracks: () => [],
  availableResolutions: () => [],
});

const { t, locale } = useI18n();
const subtitleOptions = computed(() => props.subtitleTracks.map(track => ({
  track,
  flag: subtitleFlag(track),
  label: getSubtitleTrackLabel(track, locale.value, t),
  requiresTranscode: requiresSubtitleTranscode(track.codec),
})));
const audioOptions = computed(() => props.audioTracks.map(track => ({
  track,
  flag: audioFlag(track),
  label: getAudioTrackLabel(track, locale.value, t("mediaDetail.track.audioNumber", { index: track.stream_index })),
})));

const selectedAudioFlag = computed(() => props.selectedAudioTrack && audioFlag(props.selectedAudioTrack));
const selectedSubtitleFlag = computed(() => props.selectedSubtitleTrack && subtitleFlag(props.selectedSubtitleTrack));

const emit = defineEmits<{
  "toggle-play": [];
  seek: [time: number];
  "seek-fraction": [fraction: number];
  "progress-hover": [time: number];
  "clear-hover": [];
  "set-volume": [event: Event];
  "toggle-mute": [];
  "toggle-audio-menu": [];
  "select-audio-track": [track: AudioTrackOption];
  "toggle-subtitle-menu": [];
  "select-subtitle-track": [track: SubtitleTrackOption | null];
  "toggle-resolution-menu": [];
  "select-resolution": [resolution: ResolutionOption];
  "toggle-image-menu": [];
  "set-gamma": [value: number];
  "toggle-info-panel": [];
  "toggle-fullscreen": [];
  close: [];
}>();

const progressBar = ref<HTMLDivElement | null>(null);

// Playback updates can arrive between range input and change, while the pointer is held.
// Keep the scale fixed during a drag even if the provider reports duration midway.
const scrub = ref<{ value: number; fractional: boolean } | null>(null);
const fractional = computed(() => scrub.value?.fractional ?? (!!props.allowEarlySeek && !props.duration));
const timelineTime = computed(() => {
  if (!scrub.value) return props.displayCurrentTime;
  return scrub.value.fractional ? scrub.value.value * props.duration : scrub.value.value;
});
const timelinePercent = computed(() => {
  if (!scrub.value) return props.progressPercent;
  return scrub.value.fractional ? scrub.value.value * 100 : timelineTime.value / props.duration * 100;
});

function previewSeek(event: Event) {
  scrub.value = { value: (event.target as HTMLInputElement).valueAsNumber, fractional: fractional.value };
}

function commitSeek(event: Event) {
  const value = (event.target as HTMLInputElement).valueAsNumber;
  if (fractional.value) emit("seek-fraction", value);
  else emit("seek", value);
  scrub.value = null;
}

function timeFromPointer(event: MouseEvent): number | null {
  if (!progressBar.value || props.duration === 0) {
    return null;
  }

  const rect = progressBar.value.getBoundingClientRect();
  const percent = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
  return percent * props.duration;
}



function onProgressHover(event: MouseEvent) {
  const time = timeFromPointer(event);
  if (time !== null) {
    emit("progress-hover", time);
  }
}
</script>

<template>
  <div
    v-show="visible"
    class="controls-overlay flex flex-col justify-end transition-opacity duration-300"
    :class="external ? 'pt-4 bg-black' : 'absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-transparent'"
  >
    <div class="progress-container px-4 mb-2">
      <div
        ref="progressBar"
        class="progress-bar h-1 bg-gray-600 rounded-full cursor-pointer relative"
      >
        <input type="range" min="0" :max="fractional ? 1 : duration || 1" :step="fractional ? 0.001 : 1"
          :value="fractional ? timelinePercent / 100 : timelineTime" :disabled="!allowEarlySeek && duration <= 0"
          :aria-label="$t('player.seek')" :aria-valuetext="fractional ? Math.round(timelinePercent) + '%' : formatTime(timelineTime)"
          class="absolute -top-2 z-30 h-5 w-full cursor-pointer opacity-0 focus-visible:opacity-100"
          @mousemove="onProgressHover" @mouseleave="$emit('clear-hover')" @input="previewSeek" @change="commitSeek"
          @pointercancel="scrub = null" @blur="scrub = null" />
        <div
          v-for="(range, index) in bufferedPercentages"
          :key="index"
          class="buffered-fill absolute h-full bg-gray-400 rounded-full pointer-events-none"
          :style="{
            left: `${range.start}%`,
            width: `${range.width}%`
          }"
        />

        <div
          class="progress-fill h-full bg-primary-600 rounded-full transition-all relative z-10"
          :style="{ width: `${timelinePercent}%` }"
        />

        <div
          v-if="hoverTime !== null"
          class="hover-time absolute -top-8 text-white text-xs bg-black/80 px-2 py-1 rounded-sm transform -translate-x-1/2 z-20"
          :style="{ left: `${hoverPercent}%` }"
        >
          {{ formatTime(hoverTime) }}
        </div>
      </div>
    </div>

    <div class="control-bar relative flex flex-wrap items-center gap-3 px-4 pb-4 sm:gap-4">
      <button type="button"
        class="text-white hover:text-primary-400 transition-colors"
        :aria-label="isPlaying ? $t('player.pause') : $t('player.play')"
        @click="$emit('toggle-play')"
      >
        <svg aria-hidden="true" v-if="!isPlaying" class="w-8 h-8" fill="currentColor" viewBox="0 0 20 20">
          <path d="M6.3 2.841A1.5 1.5 0 004 4.11V15.89a1.5 1.5 0 002.3 1.269l9.344-5.89a1.5 1.5 0 000-2.538L6.3 2.84z" />
        </svg>
        <svg aria-hidden="true" v-else class="w-8 h-8" fill="currentColor" viewBox="0 0 20 20">
          <path d="M5.5 3.5A.5.5 0 016 4v12a.5.5 0 01-1 0V4a.5.5 0 01.5-.5zm5 0A.5.5 0 0111 4v12a.5.5 0 01-1 0V4a.5.5 0 01.5-.5z" />
        </svg>
      </button>

      <div class="text-white text-sm">
        {{ formatTime(timelineTime) }} / {{ formatTime(duration) }}
      </div>

      <div class="flex items-center gap-2">
        <button type="button"
          class="text-white hover:text-primary-400 transition-colors"
          :aria-label="isMuted ? $t('player.unmute') : $t('player.mute')"
          @click="$emit('toggle-mute')"
        >
          <svg aria-hidden="true" v-if="isMuted || volume === 0" class="w-6 h-6" fill="currentColor" viewBox="0 0 20 20">
            <path fill-rule="evenodd" d="M9.383 3.076A1 1 0 0110 4v12a1 1 0 01-1.617.793L4.383 13H2a1 1 0 01-1-1V8a1 1 0 011-1h2.383l4-3.793a1 1 0 011.617.793zM12.293 7.293a1 1 0 011.414 0L15 8.586l1.293-1.293a1 1 0 111.414 1.414L16.414 10l1.293 1.293a1 1 0 01-1.414 1.414L15 11.414l-1.293 1.293a1 1 0 01-1.414-1.414L13.586 10l-1.293-1.293a1 1 0 010-1.414z" clip-rule="evenodd" />
          </svg>
          <svg aria-hidden="true" v-else-if="volume < 0.5" class="w-6 h-6" fill="currentColor" viewBox="0 0 20 20">
            <path fill-rule="evenodd" d="M9.383 3.076A1 1 0 0110 4v12a1 1 0 01-1.617.793L4.383 13H2a1 1 0 01-1-1V8a1 1 0 011-1h2.383l4-3.793a1 1 0 011.617.793zm2.274 4.217a1 1 0 011.414 0 3.984 3.984 0 010 5.414 1 1 0 01-1.414-1.414 1.984 1.984 0 000-2.586 1 1 0 010-1.414z" clip-rule="evenodd" />
          </svg>
          <TrackIcon v-else kind="audio" class="size-6" />
        </button>
        <input
          :aria-label="$t('player.volume')"
          type="range"
          min="0"
          max="1"
          step="0.01"
          :value="volume"
          class="volume-slider w-16 sm:w-24 h-1 bg-gray-600 rounded-lg appearance-none cursor-pointer"
          @input="$emit('set-volume', $event)"
        />
      </div>

      <template v-if="!external">
      <div class="relative z-50">
        <button type="button"
          class="text-white hover:text-primary-400 transition-colors px-3 py-1 text-sm"
          :aria-expanded="showAudioMenu" @click.stop="$emit('toggle-audio-menu')"
        >
          <TrackFlag v-if="selectedAudioFlag" :region="selectedAudioFlag" class="mr-1" />
          {{ $t('player.audio_tracks') }}
          <span v-if="audioTracks.length > 0" class="ml-1 text-xs">({{ audioTracks.length }})</span>
        </button>
        <fieldset :aria-label="$t('player.audio_tracks')"
          v-if="showAudioMenu" @keydown.esc.stop="$emit('toggle-audio-menu')"
          class="absolute bottom-full left-0 mb-2 bg-gray-900 rounded-lg shadow-lg w-max max-w-[min(24rem,80vw)] max-h-64 overflow-y-auto z-50 border border-gray-700"
        >
          <div v-if="audioTracks.length === 0" class="px-4 py-2 text-gray-400 text-sm">
            {{ $t('player.no_audio_tracks') }}
          </div>
          <button type="button"
            v-for="{ track, label, flag } in audioOptions"
            :key="track.id"
            class="block w-full px-4 py-2 text-left text-sm text-white hover:bg-surface"
            :class="{ 'bg-primary-600': selectedAudioTrack?.id === track.id }"
            @click="$emit('select-audio-track', track)"
          >
            <TrackFlag v-if="flag" :region="flag" class="mr-2" />{{ label }}
          </button>
        </fieldset>
      </div>

      <div class="relative z-50">
        <button type="button"
          class="text-white hover:text-primary-400 transition-colors px-3 py-1 text-sm"
          :aria-expanded="showSubtitleMenu" @click.stop="$emit('toggle-subtitle-menu')"
        >
          <TrackFlag v-if="selectedSubtitleFlag" :region="selectedSubtitleFlag" class="mr-1" />
          {{ $t('player.subtitles') }}
          <span v-if="subtitleTracks.length > 0" class="ml-1 text-xs">({{ subtitleTracks.length }})</span>
        </button>
        <fieldset :aria-label="$t('player.subtitles')"
          v-if="showSubtitleMenu" @keydown.esc.stop="$emit('toggle-subtitle-menu')"
          class="absolute bottom-full left-0 mb-2 bg-gray-900 rounded-lg shadow-lg w-max max-w-[min(24rem,80vw)] max-h-64 overflow-y-auto z-50 border border-gray-700"
        >
          <button type="button"
            class="block w-full px-4 py-2 text-left text-sm text-white hover:bg-surface"
            :class="{ 'bg-primary-600': selectedSubtitleTrack === null }"
            @click="$emit('select-subtitle-track', null)"
          >
            {{ $t('player.subtitle_off') }}
          </button>
          <button type="button"
            v-for="{ track, label, flag, requiresTranscode } in subtitleOptions"
            :key="track.id"
            class="block w-full px-4 py-2 text-left text-sm text-white hover:bg-surface"
            :class="{ 'bg-primary-600': selectedSubtitleTrack?.id === track.id }"
            @click="$emit('select-subtitle-track', track)"
          >
            <TrackFlag v-if="flag" :region="flag" class="mr-2" />{{ label }} <TranscodeWarning v-if="requiresTranscode" />
          </button>
        </fieldset>
      </div>

      <div class="relative z-50">
        <button type="button"
          class="text-white hover:text-primary-400 transition-colors px-3 py-1 text-sm"
          :disabled="availableResolutions.length <= 1"
          :class="{ 'opacity-50 cursor-not-allowed': availableResolutions.length <= 1 }"
          :aria-expanded="showResolutionMenu" @click.stop="$emit('toggle-resolution-menu')"
        >
          {{ $t('player.quality') }}
          <span class="ml-1 text-xs">
            ({{ selectedResolutionLabel }})
          </span>
        </button>
        <fieldset :aria-label="$t('player.quality')"
          v-if="showResolutionMenu && availableResolutions.length > 1" @keydown.esc.stop="$emit('toggle-resolution-menu')"
          class="absolute bottom-full left-0 mb-2 bg-gray-900 rounded-lg shadow-lg min-w-[180px] max-h-64 overflow-y-auto z-50 border border-gray-700"
        >
          <button type="button"
            v-for="resolution in availableResolutions"
            :key="`${resolution.width}x${resolution.height}`"
            class="block w-full px-4 py-2 text-left text-sm text-white hover:bg-surface"
            :class="{ 'bg-primary-600': selectedResolution?.width === resolution.width && selectedResolution?.height === resolution.height }"
            @click="$emit('select-resolution', resolution)"
          >
            {{ resolution.label }}
          </button>
        </fieldset>
      </div>

      <PlayerImageMenu v-if="gamma !== undefined && gammaProfile"
        :open="!!showImageMenu" :gamma="gamma" :profile="gammaProfile"
        @toggle="$emit('toggle-image-menu')" @change="$emit('set-gamma', $event)" />

      <button type="button"
        class="text-white hover:text-primary-400 transition-colors px-2 py-1"
        :aria-label="$t('player.toggle_info_panel')"
        @click="$emit('toggle-info-panel')"
      >
        <svg aria-hidden="true" class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
      </button>

      </template>
      <slot name="actions" />
      <button type="button"
        class="text-white hover:text-primary-400 transition-colors ml-auto"
        :aria-label="isFullscreen ? $t('player.exit_fullscreen') : $t('player.fullscreen')"
        @click="$emit('toggle-fullscreen')"
      >
        <svg aria-hidden="true" v-if="!isFullscreen" class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4" />
        </svg>
        <svg aria-hidden="true" v-else class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 9V4.5M9 9H4.5M9 9L3.75 3.75M9 15v4.5M9 15H4.5M9 15l-5.25 5.25M15 9h4.5M15 9V4.5M15 9l5.25-5.25M15 15h4.5M15 15v4.5m0-4.5l5.25 5.25" />
        </svg>
      </button>

      <button type="button"
        class="text-white hover:text-primary-400 transition-colors"
        :aria-label="$t('player.close')"
        @click="$emit('close')"
      >
        <svg aria-hidden="true" class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
        </svg>
      </button>
    </div>
  </div>
</template>

<style scoped>
.volume-slider::-webkit-slider-thumb {
  appearance: none;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: #3b82f6;
  cursor: pointer;
}

.volume-slider::-moz-range-thumb {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: #3b82f6;
  cursor: pointer;
  border: none;
}
</style>
