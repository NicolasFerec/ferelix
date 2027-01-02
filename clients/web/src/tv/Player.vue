<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import Icon from "../components/AdminIcon.vue";
import TrackIcon from "../components/player/TrackIcon.vue";
import TrackFlag from "../components/TrackFlag.vue";
import { getAudioTrackLabel, getSubtitleTrackLabel, reducedVideoSize } from "../services/playerUi";
import { audioFlag, subtitleFlag } from "../services/trackFlags";
import Community from "./Community.vue";
import { rendering } from "./delivery";
import { formatTime, type Schema } from "./media";
import { focus, keyName, move, restore } from "./navigation";
import Panel from "./Panel.vue";
import { playback } from "./playback";

const props = defineProps<{
    id: number;
    file: number;
    title: string;
    position: number;
    episode: boolean;
    from?: number;
    videoIndex?: number;
    audio?: number;
    sub?: number;
    preloaded?: Schema["MediaFileSchema"];
}>();
const emit = defineEmits<{ finish: [next: boolean] }>();
const { t, locale } = useI18n();
const details = ref(false);

const reporting = ref(false);
function report() {
    clearTimeout(seekTimer);
    preview.value = undefined;
    session.value?.pause(true);
    reporting.value = true;
}
const video = ref<HTMLVideoElement>();
const session = shallowRef<ReturnType<typeof playback>>();
const state = computed(() => session.value?.state);
const info = computed(() => session.value?.file.value);
const visible = ref(true);
const reducedSize = ref<string>();
function updateVideoSize() {
    const source = info.value?.video_tracks?.find(track => track.stream_index === state.value?.videoIndex);
    reducedSize.value = video.value ? reducedVideoSize(video.value, source ?? info.value) : undefined;
}
const qualityLabel = computed(() => {
    if (state.value?.height) return state.value.height + "p";
    if (state.value?.method === "Transcode" && reducedSize.value) return reducedSize.value;
    return t("web.player.originalQuality");
});
let timer: number,
    seekTimer: number,
    ending = false;
const preview = ref<number>();
const elapsed = computed(() => preview.value ?? state.value?.position ?? 0);
function percent(seconds: number) {
    return Math.max(0, Math.min(100, 100 * seconds / (info.value?.duration || 1))) + "%";
}
const playButton = ref<HTMLButtonElement>();
const timeline = ref<HTMLInputElement>();
let lastControl: number | undefined;
function restoreControl() {
    void nextTick(() => focus(document.querySelectorAll<HTMLButtonElement>(".transport button")[lastControl ?? 0]));
}
function openMenu(kind: NonNullable<typeof menu.value>) {
    lastControl = Array.from(document.querySelectorAll(".transport button")).indexOf(document.activeElement!);
    menu.value = kind;
    void restore(Math.max(0, choices.value.findIndex(c => c.id === state.value?.[kind])));
}
const menu = ref<"videoIndex" | "audio" | "sub" | "height">();
type Choice = { id: number; name: string; flag?: string };
const audioChoices = computed<Choice[]>(() => (info.value?.audio_tracks ?? []).map(track => ({
    id: track.stream_index,
    flag: audioFlag(track),
    name: getAudioTrackLabel(track, locale.value, t("audio")),
})));
const subtitleChoices = computed<Choice[]>(() => [
    { id: -1, name: t("off") },
    ...(info.value?.subtitle_tracks ?? []).map(track => {
        const option = { ...track, language: track.language ?? undefined, title: track.title ?? undefined };
        return { id: track.stream_index, name: getSubtitleTrackLabel(option, locale.value, t), flag: subtitleFlag(option) };
    }),
]);
const selectedAudio = computed(() => audioChoices.value.find(c => c.id === state.value?.audio)
    ?? audioChoices.value.find(c => c.id === info.value?.default_audio_stream_index) ?? audioChoices.value[0]);
const selectedSub = computed(() => subtitleChoices.value.find(c => c.id === state.value?.sub) ?? subtitleChoices.value[0]);
const choices = computed<Choice[]>(() => {
    if (menu.value === "height")
        return [0, ...(state.value?.heights || [])].map((n) => ({ id: n, name: n ? n + "p" : t("web.player.originalQuality") }));
    if (menu.value === "audio") return audioChoices.value;
    if (menu.value === "sub") return subtitleChoices.value;
    return (info.value?.video_tracks ?? []).map(track => ({
        id: track.stream_index,
        name: [track.stream_index, track.width && track.height ? track.width + "×" + track.height : "", track.codec].filter(Boolean).join(" · "),
    }));
});
function show() {
    visible.value = true;
    clearTimeout(timer);
    timer = window.setTimeout(() => {
        if (!menu.value && !details.value && !state.value?.paused) visible.value = false;
    }, 5000);
}
async function finish(next = false) {
    if (ending) return;
    ending = true;
    clearTimeout(seekTimer);
    await session.value?.close();
    emit("finish", next);
}
function start(at: number) {
    clearTimeout(seekTimer);
    preview.value = undefined;
    session.value?.start(at);
    show();
    if (document.activeElement !== timeline.value) restoreControl();
}
function seek(delta: number) {
    const pos = preview.value ?? state.value?.position ?? 0;
    preview.value = Math.max(0, Math.min(pos + delta, (info.value?.duration || Infinity) - 1));
    clearTimeout(seekTimer);
    seekTimer = window.setTimeout(() => start(preview.value!), 350);
    show();
}
function choose(n: number) {
    if (!menu.value || !state.value) return;
    if (state.value[menu.value] === n) {
        menu.value = undefined;
        restoreControl();
        return;
    }
    state.value[menu.value] = n;
    menu.value = undefined;
    start(state.value.position);
}
function key(e: KeyboardEvent) {
    const k = keyName(e);
    if (k === "Tab") return;
    e.preventDefault();
    const s = state.value;
    if (!s || ending) return;
    const hidden = !visible.value;
    show();
    if (k === "Escape" || k === "Backspace") {
        if (menu.value) {
            menu.value = undefined;
            restoreControl();
        } else if (!hidden && !s.failed && !s.paused) visible.value = false;
        else void finish();
    } else if (k === "MediaStop") void finish();
    else if (k === "MediaPlayPause" || k === " ") session.value?.pause();
    else if (k === "MediaPlay" || k === "MediaPause") session.value?.pause(k === "MediaPause");
    else if (k === "MediaRewind" || k === "MediaFastForward") seek(k === "MediaRewind" ? -30 : 30);
    else if (hidden && !s.failed) {
        if (k === "ArrowLeft" || k === "ArrowRight") seek(k === "ArrowLeft" ? -10 : 10);
        else if (k === "Enter" && !e.repeat) {
            if (s.undo != null || s.skip) start(s.undo ?? s.skip);
            else session.value?.pause();
        }
        void nextTick(() => focus(k === "ArrowLeft" || k === "ArrowRight" ? timeline.value : playButton.value));
    } else if (k === "ArrowUp" && !menu.value && !s.failed && e.target !== timeline.value) {
        focus(timeline.value);
    } else if (k === "ArrowDown" && e.target === timeline.value) {
        focus(playButton.value);
    } else if (e.target instanceof HTMLInputElement && k === "Enter" && !e.repeat) {
        session.value?.pause();
    } else if (e.target instanceof HTMLInputElement && (k === "ArrowLeft" || k === "ArrowRight")) {
        seek(k === "ArrowLeft" ? -10 : 10);
    } else if (k.startsWith("Arrow")) move(k);
    else if (k === "Enter" && !e.repeat) {
        if (document.activeElement instanceof HTMLButtonElement) document.activeElement.click();
        else void restore();
    }
}
defineExpose({ key });
function begin(at = props.position) {
    if (ending) return;
    session.value = playback(video.value!, props.id, props.file, at, () => void finish(true), props.from, props);
    show();
    void nextTick(() => focus(playButton.value));
}
function suspend() {
    void finish();
}
function visibility() {
    if (document.hidden) suspend();
}
onMounted(() => {
    begin();
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("pagehide", suspend);
});
watch(
    () => state.value?.failed,
    (v) => {
        if (v) {
            menu.value = undefined;
            void restore();
        }
    },
);
onUnmounted(() => {
    clearTimeout(timer);
    clearTimeout(seekTimer);
    document.removeEventListener("visibilitychange", visibility);
    window.removeEventListener("pagehide", suspend);
    void session.value?.close();
});
</script>
<template>
    <div class="player">
        <!-- biome-ignore lint/a11y/useMediaCaption: WebVTT is rendered in the synchronized caption layer on every TV. -->
        <video ref="video" @resize="updateVideoSize" @loadedmetadata="updateVideoSize" @emptied="reducedSize = undefined"></video>
        <template v-if="state">
            <div v-if="state.waiting" class="wait" role="status">
                {{ t("loading") }}
            </div>
            <div
                v-if="state.caption"
                class="caption"
                :style="{ fontSize: (2.3 * rendering.size) / 100 + 'vw' }"
                :class="{ raised: visible }"
            >
                <span>{{ state.caption }}</span>
            </div>
            <div v-if="state.failed" class="hud">
                <h2>{{ t("failed") }}</h2>
                <button type="button" @click="start(state.position)">
                    {{ t("retry") }}</button><button type="button" v-if="id" @click="report">
                    ⚑ {{ t("web.community.report") }}</button
                ><button type="button" @click="finish()">{{ t("stop") }}</button>
            </div>
            <div v-else-if="menu" class="choices box">
                <button type="button" v-for="c in choices" :key="c.id" @click="choose(c.id)">
                    {{ state[menu] === c.id ? "✓ " : "" }}<TrackFlag v-if="c.flag" :region="c.flag" />{{ c.name }}
                </button>
            </div>
            <template v-else-if="visible || state.paused">
                <h2 class="playingTitle">{{ title }}</h2>
                <div class="hud" @pointermove="show">
                    <div class="timeline" :style="{ '--played': percent(elapsed), '--loaded': percent(state.buffered) }">
                        <div class="railTrack"><div class="loaded"></div><div class="played"></div></div>
                        <input ref="timeline" type="range" :aria-label="t('seek')" :aria-valuetext="formatTime(elapsed)"
                            :value="elapsed" min="0" :max="info?.duration || 1" step="any"
                            @change="start(($event.target as HTMLInputElement).valueAsNumber)" />
                    </div>
                    <div class="transport">
                        <button ref="playButton" type="button" :aria-label="state.paused ? t('watch') : t('pause')" @click="session?.pause()">
                            <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                                <path :d="state.paused ? 'M6 3L21 12L6 21Z' : 'M5 4H10V20H5ZM14 4H19V20H14Z'" />
                            </svg>
                        </button>
                        <button v-if="episode" type="button" :aria-label="t('nextEpisode')" @click="finish(true)">
                            <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M4 4L16 12L4 20ZM17 4H20V20H17Z"/></svg>
                        </button>
                        <span class="time">{{ formatTime(elapsed) }} / {{ formatTime(info?.duration || 0) }}</span>
                        <button v-if="(info?.video_tracks?.length || 0) > 1" type="button" @click="openMenu('videoIndex')">
                            <TrackIcon kind="video" />{{ t("video") }}
                        </button>
                        <button type="button" v-if="audioChoices.length" :aria-label="t('audio')" @click="openMenu('audio')">
                            <TrackIcon kind="audio" /><TrackFlag v-if="selectedAudio?.flag" :region="selectedAudio.flag" /><span>{{ selectedAudio?.name }}</span>
                        </button>
                        <button v-if="subtitleChoices.length > 1" type="button" :aria-label="t('subs')" @click="openMenu('sub')"><TrackIcon kind="subtitle" /><TrackFlag v-if="selectedSub?.flag" :region="selectedSub.flag" /><span>{{ selectedSub?.name }}</span></button>
                        <button v-if="state.heights.length || state.height" type="button" @click="openMenu('height')">
                            <Icon name="settings" />{{ qualityLabel }}
                        </button>
                        <button type="button" v-if="id" :aria-label="t('web.community.report')" @click="report"><Icon name="issues" /></button>
                        <button type="button" :aria-label="t('playbackInfo')" @click="details = true">
                            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                                <circle cx="12" cy="12" r="9"/><path d="M12 11V17M12 7V9"/>
                            </svg>
                        </button>
                    </div>
                </div>
            </template>
            <button
                type="button"
                v-if="(state.skip || state.undo != null) && !menu && !state.failed"
                class="skip"
                @click="start(state.undo ?? state.skip)"
            >
                {{ t("web.segments." + (state.undo != null ? "undo" : state.skipLabel)) }}
            </button>
            <Panel v-if="details" @close="details = false; show()">
                <h2>{{ t("playbackInfo") }}</h2>
                <p>{{ title }} · {{ state.method }}</p>
                <p v-if="info?.width && info.height">{{ t("video") }} · {{ info.width }}×{{ info.height }} {{ info.codec?.toUpperCase() }}</p>
                <p v-if="selectedAudio">{{ t("audio") }} · <TrackFlag v-if="selectedAudio?.flag" :region="selectedAudio.flag" />{{ selectedAudio?.name }}</p>
                <p>{{ t("subs") }} · <TrackFlag v-if="selectedSub?.flag" :region="selectedSub.flag" />{{ selectedSub?.name }}</p>
            </Panel>
            <Community
                v-if="reporting"
                :item="id"
                :file="file"
                :position="state.position"
                :session="session?.sessionId() || undefined"
                :audio="state.audio"
                :sub="state.sub"
                :failed="state.failed"
                @close="
                    reporting = false;
                    show();
                "
            />
        </template>
    </div>
</template>
