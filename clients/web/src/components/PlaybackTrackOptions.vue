<script lang="ts">
export type TrackSelection = Partial<Record<"video" | "audio" | "subtitle", number>>;
</script>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { MediaFile } from "@/api/client";
import {
  type AudioTrackOption,
  audioLanguage,
  getAudioTrackLabel,
  getSubtitleTrackLabel,
  type SubtitleTrackOption,
} from "@/services/playerUi";
import { requiresSubtitleTranscode } from "@/services/subtitles";
import { audioFlag, subtitleFlag } from "@/services/trackFlags";
import DropdownSelect, { type DropdownOption } from "./DropdownSelect.vue";
import TrackIcon from "./player/TrackIcon.vue";

const props = defineProps<{ file: MediaFile }>();
const selection = defineModel<TrackSelection>({ required: true });
const { t, locale } = useI18n();
type VideoTrackOption = MediaFile["video_tracks"][number];
const videoTracks = computed(() => props.file.video_tracks ?? []);
const audioTracks = computed(() => (props.file.audio_tracks ?? []) as AudioTrackOption[]);
const subtitleTracks = computed(() => (props.file.subtitle_tracks ?? []) as SubtitleTrackOption[]);

const defaults = computed(() => ({
  video: props.file.default_video_stream_index ?? null,
  audio: props.file.default_audio_stream_index ?? null,
  subtitle: props.file.default_subtitle_stream_index ?? -1,
}));

function selectTrack(kind: keyof TrackSelection, value: string | number | null) {
  const next = { ...selection.value };
  if (typeof value === "number" && value !== defaults.value[kind]) next[kind] = value;
  else delete next[kind];
  selection.value = next;
}

const videoTrackOptions = computed<DropdownOption[]>(() => [
  ...(!videoTracks.value.length ? [{ value: null, label: t("mediaDetail.track.unknown") }] : []),
  ...videoTracks.value.map((track) => ({
    value: track.stream_index,
    technologies: track.technologies,
    label: formatVideoTrackLabel(track) || t("mediaDetail.track.unknown"),
  })),
]);
const audioTrackOptions = computed<DropdownOption[]>(() => [
  ...(!audioTracks.value.length ? [{ value: null, label: t("mediaDetail.track.unknown") }] : []),
  ...audioTracks.value.map((track) => ({
    value: track.stream_index,
    technologies: track.technologies,
    flag: audioFlag(track),
    afterLanguage: !!audioLanguage(track),
    label: getAudioTrackLabel(track, locale.value, t("mediaDetail.track.audioNumber", { index: track.stream_index })),
  })),
]);
const subtitleTrackOptions = computed<DropdownOption[]>(() => [
  { value: -1, label: t("mediaDetail.track.subtitlesOff") },
  ...subtitleTracks.value.map((track) => ({
    value: track.stream_index,
    flag: subtitleFlag(track),
    label: getSubtitleTrackLabel(track, locale.value, t),
    requiresTranscode: requiresSubtitleTranscode(track.codec),
  })),
]);
function formatVideoTrackLabel(track: VideoTrackOption): string {
  return [
    track.width && track.height ? `${track.width}x${track.height}` : null,
    track.codec?.toUpperCase(),
    getVideoRangeLabel(track),
  ]
    .filter(Boolean)
    .join(" · ");
}

function getVideoRangeLabel(track: VideoTrackOption): string | null {
  if (track.technologies?.length) return null;
  const metadata = [
    track.profile,
    track.color_space,
    track.color_primaries,
    track.color_transfer,
    track.pixel_format,
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();

  if (metadata.includes("dolby") || metadata.includes("dvhe") || metadata.includes("dovi")) {
    return "DV";
  }
  if (
    metadata.includes("smpte2084") ||
    metadata.includes("arib-std-b67") ||
    metadata.includes("hlg")
  ) {
    return "HDR";
  }
  if (track.bit_depth && track.bit_depth > 8) {
    return `${track.bit_depth}-bit`;
  }

  return null;
}

</script>

<template>
  <div class="max-w-2xl space-y-2 text-[0.8125rem] leading-5">
    <label for="video-stream" class="flex flex-col items-start gap-1 min-[520px]:flex-row min-[520px]:items-center min-[520px]:gap-3">
      <span class="flex w-24 shrink-0 items-center gap-2 text-gray-400">
        <TrackIcon kind="video" class="size-4 shrink-0" />
        {{ t("mediaDetail.tracks.video") }}
      </span>
      <DropdownSelect
        id="video-stream"
        :model-value="selection.video ?? defaults.video"
        @update:model-value="selectTrack('video', $event)"
        :options="videoTrackOptions"
        :disabled="videoTracks.length <= 1"
      />
    </label>
    <label for="audio-stream" class="flex flex-col items-start gap-1 min-[520px]:flex-row min-[520px]:items-center min-[520px]:gap-3">
      <span class="flex w-24 shrink-0 items-center gap-2 text-gray-400">
        <TrackIcon kind="audio" class="size-4 shrink-0" />
        {{ t("mediaDetail.tracks.audio") }}
      </span>
      <DropdownSelect
        id="audio-stream"
        :model-value="selection.audio ?? defaults.audio"
        @update:model-value="selectTrack('audio', $event)"
        :options="audioTrackOptions"
        :disabled="audioTrackOptions.length <= 1"
      />
    </label>
    <label for="subtitle-stream" class="flex flex-col items-start gap-1 min-[520px]:flex-row min-[520px]:items-center min-[520px]:gap-3">
      <span class="flex w-24 shrink-0 items-center gap-2 text-gray-400">
        <TrackIcon kind="subtitle" class="size-4 shrink-0" />
        {{ t("mediaDetail.tracks.subtitles") }}
      </span>
      <DropdownSelect
        id="subtitle-stream"
        :model-value="selection.subtitle ?? defaults.subtitle"
        @update:model-value="selectTrack('subtitle', $event)"
        :options="subtitleTrackOptions"
        :disabled="subtitleTrackOptions.length <= 1"
      />
    </label>
  </div>
</template>
