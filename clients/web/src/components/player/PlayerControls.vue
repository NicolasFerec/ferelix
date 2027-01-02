<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import type { GammaProfile } from "@/composables/usePlayerGamma";
import {
  type AudioTrackOption,
  audioLanguage,
  type BufferedPercentage,
  formatTime,
  getAudioTrackLabel,
  getSubtitleTrackLabel,
  type ResolutionOption,
  resolutionLabel,
  type SubtitleTrackOption,
} from "@/services/playerUi";
import { requiresSubtitleTranscode } from "@/services/subtitles";
import { audioFlag, subtitleFlag } from "@/services/trackFlags";
import TrackBadges from "../TrackBadges.vue";
import TrackFlag from "../TrackFlag.vue";
import TrackLabel from "../TrackLabel.vue";
import TranscodeWarning from "../TranscodeWarning.vue";
import PlayerImageMenu from "./PlayerImageMenu.vue";
import PlayerWindowControls from "./PlayerWindowControls.vue";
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
  videoTechnologies?: string[];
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
  summary: getAudioTrackLabel({ ...track, bitrate: null, sample_rate: null }, locale.value, t("mediaDetail.track.audioNumber", { index: track.stream_index })),
  label: getAudioTrackLabel(track, locale.value, t("mediaDetail.track.audioNumber", { index: track.stream_index })),
})));


const currentAudio = computed(() => audioOptions.value.find(option => option.track.id === props.selectedAudioTrack?.id));
const currentSubtitle = computed(() => subtitleOptions.value.find(option => option.track.id === props.selectedSubtitleTrack?.id));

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
    :class="external ? 'pt-4 bg-black' : 'pointer-events-none absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-transparent'"
  >
    <div v-if="!external" class="absolute inset-x-0 top-0 flex items-start gap-4 bg-linear-to-b from-black/80 to-transparent px-4 pt-4 pb-10 text-white sm:px-6 sm:pt-6">
      <div class="min-w-0 flex-1"><slot name="heading" /></div>
      <PlayerWindowControls class="pointer-events-auto" :is-fullscreen="isFullscreen" @toggle-fullscreen="$emit('toggle-fullscreen')" @close="$emit('close')" />
    </div>
    <div class="progress-container pointer-events-auto px-4 mb-2">
      <div
        ref="progressBar"
        class="progress-bar h-1 bg-gray-600 rounded-sm cursor-pointer relative"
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
          class="buffered-fill absolute h-full bg-gray-400 rounded-sm pointer-events-none"
          :style="{
            left: `${range.start}%`,
            width: `${range.width}%`
          }"
        />

        <div
          class="progress-fill h-full bg-primary-600 rounded-sm transition-all relative z-10"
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

    <div class="control-bar pointer-events-auto relative flex flex-wrap items-center gap-2 px-3 pb-4 min-[960px]:flex-nowrap sm:gap-4">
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

      <slot name="transport" />
      <div class="whitespace-nowrap text-white text-sm">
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
          class="volume-slider w-14 max-[402px]:w-9 max-[367px]:hidden lg:w-24 h-1 bg-gray-600 rounded-lg appearance-none cursor-pointer"
          @input="$emit('set-volume', $event)"
        />
      </div>

      <div v-if="!external" class="order-last flex w-full min-w-0 items-center gap-2 min-[960px]:order-none min-[960px]:w-auto min-[960px]:gap-4">
      <div class="z-50 min-w-0 min-[960px]:relative max-[960px]:grow">
        <button type="button"
          class="flex max-w-full items-center text-white hover:text-primary-400 transition-colors py-1 text-sm"
          :title="currentAudio?.label" :aria-label="[$t('player.audio_tracks'), currentAudio?.summary, ...(currentAudio?.track.technologies ?? [])].filter(Boolean).join(' · ')"
          :aria-expanded="showAudioMenu" @click.stop="$emit('toggle-audio-menu')"
        >
          <TrackIcon kind="audio" class="mr-1.5 size-4 shrink-0" />
          <TrackFlag v-if="currentAudio?.flag" :region="currentAudio.flag" class="mr-1.5" />
          <span class="truncate">
            <TrackLabel v-if="currentAudio" :label="currentAudio.summary" :technologies="currentAudio.track.technologies" :after-language="!!audioLanguage(currentAudio.track)" />
            <template v-else>{{ $t('player.audio_tracks') }}</template>
          </span>
        </button>
        <fieldset :aria-label="$t('player.audio_tracks')"
          v-if="showAudioMenu" @keydown.esc.stop="$emit('toggle-audio-menu')"
          class="absolute bottom-full left-4 min-[960px]:left-1/2 min-[960px]:-translate-x-1/2 mb-5 min-w-0 bg-gray-900 rounded-lg shadow-lg w-max max-w-[min(24rem,90vw)] min-[960px]:max-w-[min(24rem,45vw)] max-h-64 overflow-y-auto z-50 border border-gray-700"
        >
          <div v-if="audioTracks.length === 0" class="px-4 py-2 text-gray-400 text-sm">
            {{ $t('player.no_audio_tracks') }}
          </div>
          <button type="button"
            v-for="{ track, label, flag } in audioOptions"
            :key="track.id"
            class="flex items-center w-full px-4 py-2 text-left text-sm text-white hover:bg-surface"
            :class="{ 'bg-primary-600': selectedAudioTrack?.id === track.id }"
            @click="$emit('select-audio-track', track)"
          >
            <TrackFlag v-if="flag" :region="flag" class="mr-2" :class="{ 'max-[520px]:self-start max-[520px]:mt-1': track.technologies?.length && audioLanguage(track) }" /><TrackLabel wrap :label="label" :technologies="track.technologies" :after-language="!!audioLanguage(track)" />
          </button>
        </fieldset>
      </div>

      <div class="z-50 min-w-0 min-[960px]:relative max-[960px]:grow">
        <button type="button"
          class="flex max-w-full items-center text-white hover:text-primary-400 transition-colors py-1 text-sm"
          :title="currentSubtitle?.label" :aria-label="[$t('player.subtitles'), currentSubtitle?.label || $t('player.subtitle_off')].join(' · ')"
          :aria-expanded="showSubtitleMenu" @click.stop="$emit('toggle-subtitle-menu')"
        >
          <TrackIcon kind="subtitle" class="mr-1.5 size-4 shrink-0" />
          <TrackFlag v-if="currentSubtitle?.flag" :region="currentSubtitle.flag" class="mr-1.5" />
          <span class="truncate">{{ currentSubtitle?.label || $t('player.subtitle_off') }}</span>
        </button>
        <fieldset :aria-label="$t('player.subtitles')"
          v-if="showSubtitleMenu" @keydown.esc.stop="$emit('toggle-subtitle-menu')"
          class="absolute bottom-full left-4 min-[960px]:left-1/2 min-[960px]:-translate-x-1/2 mb-5 min-w-0 bg-gray-900 rounded-lg shadow-lg w-max max-w-[min(24rem,90vw)] min-[960px]:max-w-[min(24rem,45vw)] max-h-64 overflow-y-auto z-50 border border-gray-700"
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

      <div class="z-50 shrink-0 min-[960px]:relative">
        <button type="button"
          class="flex items-center text-white hover:text-primary-400 transition-colors py-1 text-sm"
          :aria-label="[$t('player.quality'), selectedResolutionLabel || $t('player.originalQuality'), ...(selectedResolution?.is_original ? videoTechnologies ?? [] : [])].join(' · ')"
          :disabled="availableResolutions.length <= 1"
          :class="{ 'opacity-50 cursor-not-allowed': availableResolutions.length <= 1 }"
          :aria-expanded="showResolutionMenu" @click.stop="$emit('toggle-resolution-menu')"
        >
          <TrackIcon kind="video" class="mr-1.5 size-4 shrink-0" />
          <span class="max-[480px]:max-w-24 max-[480px]:text-xs">{{ selectedResolutionLabel || $t('player.originalQuality') }}</span>
          <TrackBadges v-if="selectedResolution?.is_original" :technologies="videoTechnologies" />
        </button>
        <fieldset :aria-label="$t('player.quality')"
          v-if="showResolutionMenu && availableResolutions.length > 1" @keydown.esc.stop="$emit('toggle-resolution-menu')"
          class="absolute bottom-full right-4 min-[960px]:right-0 mb-5 bg-gray-900 rounded-lg shadow-lg min-w-[180px] max-h-64 overflow-y-auto z-50 border border-gray-700"
        >
          <button type="button"
            v-for="resolution in availableResolutions"
            :key="`${resolution.width}x${resolution.height}`"
            class="block w-full px-4 py-2 text-left text-sm text-white hover:bg-surface"
            :class="{ 'bg-primary-600': selectedResolution?.width === resolution.width && selectedResolution?.height === resolution.height }"
            @click="$emit('select-resolution', resolution)"
          >
            {{ resolutionLabel(resolution, t('player.originalQuality')) }}
            <TrackBadges v-if="resolution.is_original" :technologies="videoTechnologies" />
          </button>
        </fieldset>
      </div>

      </div>

      <PlayerImageMenu v-if="!external && gamma !== undefined && gammaProfile"
        :open="!!showImageMenu" :gamma="gamma" :profile="gammaProfile"
        @toggle="$emit('toggle-image-menu')" @change="$emit('set-gamma', $event)" />
      <slot name="actions" />
      <button v-if="!external" type="button"
        class="text-white hover:text-primary-400 transition-colors ml-auto py-1"
        :aria-label="$t('player.toggle_info_panel')"
        @click="$emit('toggle-info-panel')"
      >
        <svg aria-hidden="true" class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
      </button>
      <PlayerWindowControls v-else class="ml-auto" :is-fullscreen="isFullscreen" @toggle-fullscreen="$emit('toggle-fullscreen')" @close="$emit('close')" />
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
