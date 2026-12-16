<script lang="ts">
// Emit separate files so browsers only download flags for visible tracks.
const flags = import.meta.glob<string>("/node_modules/flag-icons/flags/4x3/??.svg", {
  eager: true,
  query: "?no-inline",
  import: "default",
});
</script>

<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{ region: string }>();
const src = computed(() => flags[`/node_modules/flag-icons/flags/4x3/${props.region.toLowerCase()}.svg`]);
</script>

<template>
  <img v-if="src" :src="src" alt="" aria-hidden="true" width="16" height="12"
    class="inline-block h-3 w-4 shrink-0 rounded-[2px] align-middle ring-1 ring-white/15" />
</template>
