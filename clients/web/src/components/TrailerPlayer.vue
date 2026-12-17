<script setup lang="ts">
import { defineAsyncComponent, onBeforeUnmount, onMounted, ref, shallowRef, useTemplateRef } from "vue";
import { type ItemDetail, type MediaFile, media } from "@/api/client";
import type { PlaybackRestoreState } from "@/composables/usePlayerPlayback";
import HostedTrailer from "./player/HostedTrailer.vue";

const CustomVideoPlayer = defineAsyncComponent(() => import("./CustomVideoPlayer.vue"));
const props = defineProps<{ trailer: NonNullable<ItemDetail["trailer"]>; label: string }>();
const emit = defineEmits<{ close: [] }>();
const dialog = useTemplateRef<HTMLDialogElement>("dialog");
const screen = useTemplateRef<HTMLDivElement>("screen");
const hosted = useTemplateRef<InstanceType<typeof HostedTrailer>>("hosted");
const fullscreen = ref(false);
const file = shallowRef<MediaFile>();
const failed = ref(false);
const restore = shallowRef<PlaybackRestoreState>();
const version = ref(0);
const controller = new AbortController();

function fullscreenChanged() {
  if (document.fullscreenElement === screen.value) fullscreen.value = true;
  else if (fullscreen.value && !document.fullscreenElement) emit("close");
}
function enterFullscreen() {
  // A dialog cannot itself enter fullscreen. Keep it viewport-sized if denied.
  screen.value?.requestFullscreen?.().catch(() => {});
}
onMounted(async () => {
  document.addEventListener("fullscreenchange", fullscreenChanged);
  dialog.value?.showModal();
  screen.value?.focus({ preventScroll: true });
  enterFullscreen();
  if ("media_file_id" in props.trailer) {
    try {
      file.value = await media.getMediaFile(props.trailer.media_file_id, controller.signal);
    } catch {
      if (!controller.signal.aborted) failed.value = true;
    }
  }
});
onBeforeUnmount(() => {
  controller.abort();
  document.removeEventListener("fullscreenchange", fullscreenChanged);
  if (screen.value && document.fullscreenElement === screen.value) void document.exitFullscreen().catch(() => {});
  dialog.value?.close();
});
</script>

<template>
  <dialog ref="dialog" :aria-label="label" class="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none bg-black p-0 text-white" @cancel.prevent="emit('close')" @keydown.esc.stop.prevent="emit('close')">
    <div ref="screen" @keydown="hosted?.handleKeyDown($event)" tabindex="-1" class="outline-none flex size-full flex-col bg-black">
      <HostedTrailer ref="hosted" v-if="'embed_url' in trailer && trailer.embed_url" :src="trailer.embed_url" :label="label" :site="trailer.site" :url="trailer.url"
        :fullscreen="fullscreen" @fullscreen="fullscreen ? emit('close') : enterFullscreen()" @close="emit('close')" />
      <CustomVideoPlayer v-else-if="file" :key="version" :media-file="file" :initial-position-seconds="0"
        :initial-audio-stream-index="file.default_audio_stream_index ?? undefined"
        :initial-video-stream-index="file.default_video_stream_index ?? undefined"
        :initial-subtitle-stream-index="file.default_subtitle_stream_index ?? undefined"
        :restore-state="restore" @restore="restore = $event; version++" @close="emit('close')" @ended="emit('close')" />
      <div v-else class="m-auto text-center">
        <p role="status">{{ $t(failed ? 'mediaDetail.loadFailed' : 'common.loading') }}</p>
        <button type="button" class="button-secondary mt-4" @click="emit('close')">{{ $t('player.close') }}</button>
      </div>
    </div>
  </dialog>
</template>
