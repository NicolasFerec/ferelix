<script setup lang="ts">
import { computed } from "vue";
import TrackBadges from "./TrackBadges.vue";

const props = defineProps<{ label: string; technologies?: string[]; afterLanguage?: boolean; wrap?: boolean }>();

// Keep the dubbing variant with the language in the first segment.
const split = computed(() => props.afterLanguage && props.technologies?.length ? props.label.indexOf(" · ") : -1);
</script>

<template>
  <span class="flex min-w-0 items-center" :class="{ 'max-[520px]:flex-wrap': wrap && split > 0 }">
    <span :class="split > 0 ? 'max-w-[65%] shrink-0 truncate' : wrap ? 'min-w-0 break-words' : 'truncate'">{{ split > 0 ? label.slice(0, split) : label }}</span>
    <TrackBadges :technologies="technologies" />
    <span v-if="split > 0" :class="wrap ? 'min-w-0 break-words max-[520px]:basis-full max-[520px]:text-xs' : 'truncate'"><span class="whitespace-pre" :class="{ 'max-[520px]:hidden': wrap }"> · </span>{{ label.slice(split + 3) }}</span>
  </span>
</template>
