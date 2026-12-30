<script lang="ts">
// Remember only content versions. The browser owns the image cache.
const previews = new Set<string>();
</script>

<script setup lang="ts">
import { computed, ref, watch } from "vue";

defineOptions({ inheritAttrs: false });
const props = defineProps<{ src?: string | null; alt?: string; eager?: boolean }>();
// Let the browser use the original on high-density screens. Only Ferelix
// item posters have a small variant, never rewrite remote or signed image URLs.
const emit = defineEmits<{ settled: [] }>();
const card = computed(() => {
  const src = props.src;
  return src && /^\/api\/v1\/items\/\d+\/images\/poster\?[^,\s#]+$/.test(src) ? src + "&card=true" : undefined;
});
const version = computed(() => card.value && new URL(card.value, location.origin).searchParams.get("v"));
const candidates = computed(() => {
  if (!props.eager && card.value) return `${card.value} 300w, ${props.src} 780w`;
});
const failed = ref(false);
const preview = ref<string>();
watch([() => props.src, () => props.eager], () => {
  failed.value = false;
  preview.value = props.eager && version.value && previews.has(version.value) ? card.value : undefined;
}, { immediate: true });

function loaded(event: Event) {
  const image = event.target as HTMLImageElement;
  if (!props.eager && version.value && card.value && image.currentSrc === new URL(card.value, location.origin).href) {
    previews.add(version.value);
    if (previews.size > 128) previews.delete(previews.values().next().value as string);
  }
  preview.value = undefined;
  emit("settled");
}
</script>

<template>
  <img v-if="preview" :src="preview" alt="" referrerpolicy="no-referrer"
    class="pointer-events-none absolute inset-0 size-full object-cover" @error="preview = undefined" />
  <img v-if="src && !failed" v-bind="$attrs" :key="src" :sizes="candidates ? 'auto, 210px' : undefined"
    :srcset="candidates" :fetchpriority="eager ? 'high' : undefined" :src="src" :alt="alt ?? ''" :loading="eager ? 'eager' : 'lazy'" decoding="async" referrerpolicy="no-referrer"
    class="size-full object-cover" @load="loaded" @error="failed = true; emit('settled')" />
  <span v-else-if="!preview" v-bind="$attrs" class="grid size-full place-items-center bg-surface text-muted/45" aria-hidden="true">
    <svg aria-hidden="true" class="w-2/5" viewBox="0 0 26 22" fill="currentColor">
      <path fill-rule="evenodd" d="M1.5 0h23A1.5 1.5 0 0 1 26 1.5v19a1.5 1.5 0 0 1-1.5 1.5h-23A1.5 1.5 0 0 1 0 20.5v-19A1.5 1.5 0 0 1 1.5 0ZM3 3v16l4.7-4.7a1 1 0 0 1 1.4 0l4.7 4.7h3l-5.4-5.4 5.3-5.3a1 1 0 0 1 1.4 0l4.9 5V3Z" />
      <circle cx="7.5" cy="7.5" r="2.4" />
    </svg>
  </span>
</template>
