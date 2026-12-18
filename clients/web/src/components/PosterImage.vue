<script setup lang="ts">
import { computed, ref, watch } from "vue";

const props = defineProps<{ src?: string | null; alt?: string; eager?: boolean }>();
// Let the browser use the original on high-density screens. Only Ferelix
// item posters have a small variant, never rewrite remote or signed image URLs.
const candidates = computed(() => {
  const { src, eager } = props;
  if (eager || !src || !/^\/api\/v1\/items\/\d+\/images\/poster\?[^,\s#]+$/.test(src)) return;
  return `${src}&card=true 300w, ${src} 780w`;
});
const failed = ref(false);
watch(() => props.src, () => {
  failed.value = false;
});
</script>

<template>
  <img v-if="src && !failed" :key="src" :sizes="candidates ? 'auto, 210px' : undefined"
    :srcset="candidates" :src="src" :alt="alt ?? ''" :loading="eager ? 'eager' : 'lazy'" decoding="async" referrerpolicy="no-referrer"
    class="size-full object-cover" @error="failed = true" />
  <span v-else class="grid size-full place-items-center bg-surface text-muted/45" aria-hidden="true">
    <svg aria-hidden="true" class="w-2/5" viewBox="0 0 26 22" fill="currentColor">
      <path fill-rule="evenodd" d="M1.5 0h23A1.5 1.5 0 0 1 26 1.5v19a1.5 1.5 0 0 1-1.5 1.5h-23A1.5 1.5 0 0 1 0 20.5v-19A1.5 1.5 0 0 1 1.5 0ZM3 3v16l4.7-4.7a1 1 0 0 1 1.4 0l4.7 4.7h3l-5.4-5.4 5.3-5.3a1 1 0 0 1 1.4 0l4.9 5V3Z" />
      <circle cx="7.5" cy="7.5" r="2.4" />
    </svg>
  </span>
</template>
