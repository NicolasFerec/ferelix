<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from "vue";
import PlayerControls from "./PlayerControls.vue";

const props = defineProps<{ src: string; label: string; site: string; url: string; fullscreen: boolean }>();
const emit = defineEmits<{ close: []; fullscreen: [] }>();
const muted = ref(false);
const hover = ref<number | null>(null);
const visible = ref(true);
let hideTimer: number | undefined;
const frame = useTemplateRef<HTMLIFrameElement>("frame");
const origin = new URL(props.src).origin;
const youtube = origin === "https://www.youtube-nocookie.com";
const vimeo = origin === "https://player.vimeo.com";
const playing = ref(false);
const position = ref(0);
const duration = ref(0);
const volume = ref(100);
const nativeControls = ref(!youtube && !vimeo);
const ready = ref(false);
let fallback: number | undefined;

const src = computed(() => {
  const url = new URL(props.src);
  if (youtube) {
    url.searchParams.set("rel", "0");
    url.searchParams.set("fs", "0");
    url.searchParams.set("iv_load_policy", "3");
    if (!nativeControls.value) {
      url.searchParams.set("enablejsapi", "1");
      url.searchParams.set("origin", window.location.origin);
      url.searchParams.set("controls", "0");
    }
  } else if (vimeo) {
    if (!nativeControls.value) url.searchParams.set("controls", "0");
    for (const key of ["title", "byline", "portrait", "badge"]) url.searchParams.set(key, "0");
  }
  return url.href;
});

// Keep the provider isolated in its iframe, including when controls are external.
function send(message: object) {
  frame.value?.contentWindow?.postMessage(JSON.stringify(message), origin);
}
function command(func: string, ...args: unknown[]) {
  send({ event: "command", func, args });
}
function connect() {
  if (nativeControls.value) {
    if (vimeo) send({ method: "addEventListener", value: "ended" });
    return;
  }
  if (vimeo) {
    for (const value of ["play", "pause", "ended", "timeupdate", "volumechange"]) send({ method: "addEventListener", value });
  } else {
    send({ event: "listening", id: 1 });
    command("addEventListener", "onStateChange");
  }
  window.clearTimeout(fallback);
  fallback = window.setTimeout(() => {
    if (!ready.value) nativeControls.value = true;
  }, 6000);
}
function receive(event: MessageEvent) {
  if (event.origin !== origin || event.source !== frame.value?.contentWindow) return;
  let data = event.data;
  if (typeof data === "string") {
    try { data = JSON.parse(data); } catch { return; }
  }
  if (vimeo && data) {
    if (data.event === "ended") emit("close");
    if (data.event === "play" || data.event === "pause" || data.event === "timeupdate") {
      ready.value = true;
      if (data.event !== "timeupdate") playing.value = data.event === "play";
      if (Number.isFinite(data.data?.seconds)) position.value = data.data.seconds;
      if (Number.isFinite(data.data?.duration)) duration.value = data.data.duration;
    }
    if (data.event === "volumechange" && Number.isFinite(data.data?.volume)) {
      volume.value = data.data.volume * 100;
      muted.value = data.data.muted;
    }
    return;
  }
  if (!youtube || nativeControls.value || !data) return;
  const info = data.info;
  const state = data.event === "onStateChange" ? info : info?.playerState;
  if (state === 0) emit("close");
  if (state === 1 || state === 2 || state === 5 || state === -1) playing.value = state === 1;
  if (typeof state === "number" || data.event === "onReady") ready.value = true;
  if (Number.isFinite(info?.currentTime)) position.value = info.currentTime;
  if (Number.isFinite(info?.duration)) duration.value = info.duration;
  if (Number.isFinite(info?.volume)) volume.value = info.volume;
  if (typeof info?.muted === "boolean") muted.value = info.muted;
}

function showControls() {
  visible.value = true;
  window.clearTimeout(hideTimer);
  if (playing.value) hideTimer = window.setTimeout(() => { visible.value = false; }, 3000);
}
watch(playing, showControls);
function togglePlay() {
  if (vimeo) send({ method: playing.value ? "pause" : "play" });
  else command(playing.value ? "pauseVideo" : "playVideo");
}
function seek(time: number) {
  if (vimeo) send({ method: "setCurrentTime", value: time });
  else command("seekTo", time, true);
}
function toggleMute() {
  if (vimeo) send({ method: "setMuted", value: !muted.value });
  else command(muted.value ? "unMute" : "mute");
  muted.value = !muted.value;
}
function setVolume(event: Event) {
  const value = (event.target as HTMLInputElement).valueAsNumber;
  if (muted.value) toggleMute();
  volume.value = value * 100;
  if (vimeo) send({ method: "setVolume", value });
  else command("setVolume", volume.value);
}
onMounted(() => window.addEventListener("message", receive));
onBeforeUnmount(() => {
  window.clearTimeout(fallback);
  window.clearTimeout(hideTimer);
  window.removeEventListener("message", receive);
});
</script>

<template>
  <iframe ref="frame" :src="src" :title="label" class="min-h-0 w-full flex-1 border-0" allow="autoplay; encrypted-media; fullscreen" allowfullscreen referrerpolicy="strict-origin-when-cross-origin" @load="connect"></iframe>
  <!-- Cross-origin frames do not bubble pointer events. Keep the control strip reachable while faded. -->
  <div class="shrink-0 transition-opacity duration-300 has-[:focus-visible]:opacity-100" :class="{ 'opacity-0': !visible && !nativeControls }" @pointermove="showControls" @pointerdown="showControls" @focusin="showControls">
    <PlayerControls v-if="!nativeControls" external visible :is-playing="playing" :display-current-time="position" :duration="duration"
      :volume="volume / 100" :is-muted="muted" :is-fullscreen="fullscreen" :progress-percent="duration ? position / duration * 100 : 0"
      :hover-time="hover" :hover-percent="hover && duration ? hover / duration * 100 : 0" :buffered-percentages="[]"
      @toggle-play="togglePlay" @seek="seek" @set-volume="setVolume" @toggle-mute="toggleMute" @toggle-fullscreen="emit('fullscreen')"
      @progress-hover="hover = $event" @clear-hover="hover = null" @close="emit('close')">
      <template #actions>
        <a :href="url" target="_blank" rel="noopener noreferrer" :title="$t('mediaDetail.openTrailer', { site })" :aria-label="$t('mediaDetail.openTrailer', { site })" class="hover:text-primary-400">
          <svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 4h6v6m0-6L10 14m0-9H4v15h15v-6"/></svg>
        </a>
      </template>
    </PlayerControls>
    <div v-else class="flex items-center justify-between p-3">
      <a :href="url" target="_blank" rel="noopener noreferrer">{{ $t('mediaDetail.openTrailer', { site }) }}</a>
      <button type="button" @click="emit('close')">{{ $t('player.close') }}</button>
    </div>
  </div>
</template>
