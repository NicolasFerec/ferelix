<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import TrackFlag from "../components/TrackFlag.vue";
import { getAudioTrackLabel } from "../services/playerUi";
import { audioFlag } from "../services/trackFlags";
import type { FileInfo } from "./runtime";

const props = defineProps<{ file: FileInfo; audio?: number; video?: number; sub?: number }>();
const emit = defineEmits<{ choose: [track: "audio" | "video" | "subs"] }>();
const { t, locale } = useI18n();
const audioTrack = computed(
    () =>
        props.file.audio_tracks?.find(
            (a) => a.stream_index === (props.audio ?? props.file.default_audio_stream_index),
        ) ?? props.file.audio_tracks?.[0],
);
const videoTrack = computed(
    () =>
        props.file.video_tracks?.find(
            (a) => a.stream_index === (props.video ?? props.file.default_video_stream_index),
        ) ?? props.file.video_tracks?.[0],
);
</script>
<template>
    <div class="tracks">
        <small>▭ {{ t("video") }}</small
        ><button type="button" v-if="(file.video_tracks?.length || 0) > 1" @click="emit('choose', 'video')">
            {{ videoTrack?.width }}×{{ videoTrack?.height }} · {{ videoTrack?.codec?.toUpperCase() }} ﹀</button
        ><span v-else
            >{{ videoTrack?.width || file.width }}×{{ videoTrack?.height || file.height }} ·
            {{ (videoTrack?.codec || file.codec)?.toUpperCase() }}</span
        ><small>◖ {{ t("audio") }}</small>
        <button type="button" :disabled="!file.audio_tracks?.length" @click="emit('choose', 'audio')">
            <TrackFlag v-if="audioTrack && audioFlag(audioTrack)" :region="audioFlag(audioTrack)!" />
            {{ audioTrack ? getAudioTrackLabel(audioTrack, locale, t("auto")) : t("off") }} ﹀
        </button>
        <small>▤ {{ t("subs") }}</small>
        <button type="button" @click="emit('choose', 'subs')">
            {{
                file.subtitle_tracks?.find((a) => a.stream_index === (sub ?? file?.default_subtitle_stream_index))
                    ?.language || t("off")
            }}
            ﹀
        </button>
    </div>
</template>
