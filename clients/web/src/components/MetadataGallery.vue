<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { ArtworkOption } from "@/api/client";

const props = defineProps<{
  role: ArtworkOption["role"];
  current?: string | null;
  options: ArtworkOption[];
  loading: boolean;
  failed: boolean;
}>();
const selected = defineModel<string | File>();
defineEmits<{ retry: [] }>();
const limit = ref(12);
const preview = ref("");
const images = computed(() => props.options.filter((o) => o.role === props.role));
watch(selected, (file, _, cleanup) => {
  preview.value = "";
  if (file instanceof File) {
    const url = URL.createObjectURL(file);
    preview.value = url;
    cleanup(() => URL.revokeObjectURL(url));
  }
});
function upload(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (file) selected.value = file;
  input.value = "";
}
</script>
<template>
  <section class="space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex">
        <slot />
        <label
          class="relative flex cursor-pointer items-center rounded-r-xl border border-outline px-4 py-2.5 text-sm hover:bg-white/5 focus-within:ring-2 focus-within:ring-primary-400"
        >
          {{ $t("metadata.upload") }}
          <input
            :id="'metadata-image-' + role"
            class="sr-only"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            @change="upload"
          />
        </label>
      </div>
      <button v-if="selected" type="button" class="text-sm text-primary-300" @click="selected = undefined">
        {{ $t("metadata.undo") }}
      </button>
      <span v-else-if="images.length" class="text-sm text-muted">TMDB · {{ images.length }}</span>
    </div>
    <p v-if="loading" role="status" class="text-sm text-muted">{{ $t("common.loading") }}</p>
    <p v-else-if="failed" role="alert" class="text-sm text-muted">
      {{ $t("metadata.imagesFailed") }}
      <button type="button" class="underline" @click="$emit('retry')">{{ $t("common.retry") }}</button>
    </p>
    <p v-else-if="!images.length" class="text-sm text-muted">{{ $t("metadata.noImages") }}</p>
    <div class="grid gap-3" :class="role === 'poster' ? 'grid-cols-2 sm:grid-cols-3' : 'grid-cols-1 sm:grid-cols-2'">
      <button
        v-if="current || preview"
        type="button"
        class="tile"
        :aria-pressed="!selected || !!preview"
        @click="selected = undefined"
      >
        <img
          :src="preview || current || undefined"
          alt=""
          :class="role === 'poster' ? 'aspect-2/3' : 'aspect-video'"
          class="w-full object-cover"
        />
        <span class="absolute bottom-2 left-2 rounded bg-black/80 px-2 py-1 text-xs">{{
          $t(preview ? "metadata.local" : "metadata.current")
        }}</span>
      </button>
      <button
        v-for="(image, i) in images.slice(0, limit)"
        :key="image.path"
        class="tile"
        type="button"
        :aria-pressed="selected === image.path"
        @click="selected = selected === image.path ? undefined : image.path"
      >
        <img
          :src="image.preview_url"
          :alt="$t('metadata.' + role) + ' ' + (i + 1)"
          loading="lazy"
          referrerpolicy="no-referrer"
          :class="role === 'poster' ? 'aspect-2/3' : 'aspect-video'"
          class="w-full object-cover"
        />
        <span
          v-if="image.language"
          class="absolute bottom-2 left-2 rounded bg-black/75 px-1.5 py-0.5 text-xs uppercase"
          >{{ image.language }}</span
        >
      </button>
    </div>
    <button v-if="limit < images.length" type="button" class="button-secondary w-full" @click="limit += 12">
      {{ $t("metadata.more") }}
    </button>
  </section>
</template>
<style scoped>
.tile {
  position: relative;
  overflow: hidden;
  border-radius: var(--ui-radius);
  background: black;
  cursor: pointer;
}
.tile:hover {
  outline: 2px solid white;
}
.tile[aria-pressed="true"] {
  outline: 3px solid var(--color-primary-400);
  outline-offset: 1px;
}
.tile[aria-pressed="true"]::after {
  content: "✓";
  position: absolute;
  top: 0.5rem;
  right: 0.5rem;
  width: 1.75rem;
  line-height: 1.75rem;
  border-radius: var(--ui-radius);
  background: var(--color-primary-600);
  color: white;
}
</style>
