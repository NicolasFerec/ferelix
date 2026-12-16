<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useTemplateRef } from "vue";
import { formatTime } from "@/services/playerUi";

const props = defineProps<{ src: string; label: string; site: string; url: string }>();
const emit = defineEmits<{ close: [] }>();
const dialog = useTemplateRef<HTMLDialogElement>("dialog");
const screen = useTemplateRef<HTMLDivElement>("screen");
const frame = useTemplateRef<HTMLIFrameElement>("frame");
const origin = new URL(props.src).origin;
const youtube = origin === "https://www.youtube-nocookie.com";
const vimeo = origin === "https://player.vimeo.com";
const playing = ref(false);
const position = ref(0);
const duration = ref(0);
const volume = ref(100);
const nativeControls = ref(!youtube);
const ready = ref(false);
let fallback: number | undefined;
let entered = false;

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
  if (vimeo) send({ method: "addEventListener", value: "ended" });
  if (!youtube || nativeControls.value) return;
  send({ event: "listening", id: 1 });
  command("addEventListener", "onStateChange");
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
  if (vimeo && data?.event === "ended") emit("close");
  if (!youtube || nativeControls.value || !data) return;
  const info = data.info;
  const state = data.event === "onStateChange" ? info : info?.playerState;
  if (state === 0) emit("close");
  if (state === 1 || state === 2 || state === 5 || state === -1) playing.value = state === 1;
  if (typeof state === "number" || data.event === "onReady") ready.value = true;
  if (Number.isFinite(info?.currentTime)) position.value = info.currentTime;
  if (Number.isFinite(info?.duration)) duration.value = info.duration;
  if (Number.isFinite(info?.volume)) volume.value = info.muted ? 0 : info.volume;
}
function setVolume(value: number) {
  volume.value = value;
  command("unMute");
  command("setVolume", value);
}
function fullscreenChanged() {
  if (document.fullscreenElement === screen.value) entered = true;
  else if (entered && !document.fullscreenElement) emit("close");
}
onMounted(() => {
  window.addEventListener("message", receive);
  document.addEventListener("fullscreenchange", fullscreenChanged);
  dialog.value?.showModal();
  // A dialog cannot itself enter fullscreen. Keep it viewport-sized if denied.
  screen.value?.requestFullscreen?.().catch(() => {});
});
onBeforeUnmount(() => {
  window.clearTimeout(fallback);
  window.removeEventListener("message", receive);
  document.removeEventListener("fullscreenchange", fullscreenChanged);
  if (screen.value && document.fullscreenElement === screen.value) void document.exitFullscreen().catch(() => {});
  dialog.value?.close();
});
</script>

<template>
  <dialog ref="dialog" :aria-label="label" class="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none bg-black p-0 text-white" @cancel.prevent="emit('close')" @keydown.esc.stop.prevent="emit('close')">
    <div ref="screen" class="flex size-full flex-col bg-black">
      <iframe ref="frame" :src="src" :title="label" class="min-h-0 w-full flex-1 border-0" allow="autoplay; encrypted-media; fullscreen" allowfullscreen referrerpolicy="strict-origin-when-cross-origin" @load="connect"></iframe>
      <div class="flex h-12 shrink-0 items-center gap-2 px-2 sm:gap-4 sm:px-5">
        <template v-if="!nativeControls">
          <button type="button" class="grid size-10 shrink-0 place-items-center hover:text-primary-300" :aria-label="$t(playing ? 'player.pause' : 'player.play')" @click="command(playing ? 'pauseVideo' : 'playVideo')">
            <svg aria-hidden="true" viewBox="0 0 24 24" class="size-6" fill="currentColor"><path :d="playing ? 'M5 4h5v16H5zM14 4h5v16h-5z' : 'M6 4v16l14-8z'" /></svg>
          </button>
          <span class="hidden text-sm tabular-nums sm:block">{{ formatTime(position) }}</span>
          <input type="range" min="0" :max="duration" :value="position" :disabled="!duration" :aria-label="$t('player.seek')" class="min-w-0 flex-1 accent-primary-500" @change="command('seekTo', ($event.target as HTMLInputElement).valueAsNumber, true)" />
          <span class="text-sm tabular-nums">{{ formatTime(duration) }}</span>
          <input type="range" min="0" max="100" :value="volume" :aria-label="$t('player.volume')" class="w-16 accent-primary-500 sm:w-24" @input="setVolume(($event.target as HTMLInputElement).valueAsNumber)" />
        </template>
        <a class="ml-auto grid size-10 shrink-0 place-items-center text-muted hover:text-white" :href="url" target="_blank" rel="noopener noreferrer" :title="$t('mediaDetail.openTrailer', { site })" :aria-label="$t('mediaDetail.openTrailer', { site })">
          <svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 4h6v6m0-6L10 14m0-9H4v15h15v-6"/></svg>
        </a>
        <button type="button" autofocus class="grid size-10 shrink-0 place-items-center hover:text-primary-300" :aria-label="$t('player.close')" @click="emit('close')">
          <svg aria-hidden="true" class="size-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 5l14 14M19 5 5 19"/></svg>
        </button>
      </div>
    </div>
  </dialog>
</template>
