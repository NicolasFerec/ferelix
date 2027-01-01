<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import Community from "./Community.vue";
import { rendering } from "./delivery";
import { formatTime, type Schema } from "./media";
import { keyName, move, restore } from "./navigation";
import { playback } from "./playback";
import { runtime } from "./runtime";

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
const { t } = useI18n();

const reporting = ref(false);
function report() {
    clearTimeout(seekTimer);
    preview.value = undefined;
    session.value?.pause(true);
    reporting.value = true;
}
const native = runtime.native;
const video = ref<HTMLVideoElement>();
const session = shallowRef<ReturnType<typeof playback>>();
const state = computed(() => session.value?.state);
const info = computed(() => session.value?.file.value);
const visible = ref(true);
let timer: number,
    seekTimer: number,
    ending = false;
const preview = ref<number>();
const menu = ref<"videoIndex" | "audio" | "sub" | "height">();
const choices = computed(() => {
    if (menu.value === "height")
        return [0, ...(state.value?.heights || [])].map((n) => ({ id: n, name: n ? n + "p" : t("auto") }));
    const tracks =
        (menu.value === "videoIndex"
            ? info.value?.video_tracks
            : menu.value === "audio"
              ? info.value?.audio_tracks
              : info.value?.subtitle_tracks) || [];
    return [
        ...(menu.value === "sub" ? [{ id: -1, name: t("off") }] : []),
        ...tracks.map((a) => ({
            id: a.stream_index,
            name: [
                a.stream_index,
                "language" in a ? a.language : undefined,
                "title" in a ? a.title : undefined,
                a.codec,
            ]
                .filter((v) => v != null)
                .join(" · "),
        })),
    ];
});
function show() {
    visible.value = true;
    clearTimeout(timer);
    timer = window.setTimeout(() => {
        if (!menu.value && !state.value?.paused) visible.value = false;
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
    void restore();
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
            void restore();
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
        void restore();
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
    void restore();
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
        <!-- biome-ignore lint/a11y/useMediaCaption: WebVTT is rendered in the synchronized caption layer for both engines. -->
        <video v-show="!native" ref="video"></video>
        <template v-if="state">
            <div v-if="state.waiting" class="wait">{{ t("loading") }}</div>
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
                <button type="button" @click="session?.close().then(() => begin(state?.position))">
                    {{ t("retry") }}</button><button type="button" v-if="id" @click="report">
                    ⚑ {{ t("web.community.report") }}</button
                ><button type="button" @click="finish()">{{ t("stop") }}</button>
            </div>
            <div v-else-if="menu" class="choices box">
                <button type="button" v-for="c in choices" :key="c.id" @click="choose(c.id)">
                    {{ state[menu] === c.id ? "✓ " : "" }}{{ c.name }}
                </button>
            </div>
            <div v-else-if="visible || state.paused" class="hud" @pointermove="show">
                <h2>{{ title }}</h2>
                <input
                    type="range"
                    :aria-label="t('seek')"
                    :value="preview ?? state.position"
                    min="0"
                    :max="info?.duration || 1"
                    @change="start(($event.target as HTMLInputElement).valueAsNumber)"
                />
                <p>
                    {{ formatTime(preview ?? state.position) }} / {{ formatTime(info?.duration || 0) }} ·
                    {{ state.method }}
                </p>
                <button type="button" @click="session?.pause()">
                    {{ state.paused ? t("watch") : t("pause") }}
                </button>
                <button type="button" @click="seek(-10)">−10 s</button
                ><button type="button" @click="seek(10)">+10 s</button>
                <button
                    type="button"
                    v-if="(info?.video_tracks?.length || 0) > 1"
                    @click="
                        menu = 'videoIndex';
                        restore();
                    "
                >
                    {{ t("video") }}
                </button>
                <button
                    type="button"
                    v-if="info?.audio_tracks?.length"
                    @click="
                        menu = 'audio';
                        restore();
                    "
                >
                    {{ t("audio") }}
                </button>
                <button
                    type="button"
                    @click="
                        menu = 'sub';
                        restore();
                    "
                >
                    {{ t("subs") }}
                </button>
                <button
                    type="button"
                    @click="
                        menu = 'height';
                        restore();
                    "
                >
                    {{ t("quality") }}
                </button>
                <button type="button" v-if="episode" @click="finish(true)">{{ t("nextEpisode") }}</button>
                <button type="button" v-if="id" @click="report">⚑ {{ t("web.community.report") }}</button
                ><button type="button" @click="finish()">{{ t("stop") }}</button>
            </div>
            <button
                type="button"
                v-if="(state.skip || state.undo != null) && !menu && !state.failed"
                class="skip"
                @click="start(state.undo ?? state.skip)"
            >
                {{ t("web.segments." + (state.undo != null ? "undo" : state.skipLabel)) }}
            </button>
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
