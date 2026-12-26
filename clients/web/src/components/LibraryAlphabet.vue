<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{
  counts: Record<string, number>;
  descending: boolean;
  firstVisible: number;
}>();
const emit = defineEmits<{ jump: [offset: number] }>();
const entries = computed(() => {
  const alphabet = Array.from("#ABCDEFGHIJKLMNOPQRSTUVWXYZ");
  let offset = 0;
  return (props.descending ? alphabet.reverse() : alphabet).map(letter => {
    const count = props.counts[letter] ?? 0;
    const entry = { letter, offset, count };
    offset += count;
    return entry;
  });
});
</script>

<template>
  <nav class="fixed right-0 top-24 bottom-[calc(var(--mobile-nav-height)+0.75rem)] z-20 flex w-6 flex-col select-none sm:w-8"
    :aria-label="$t('library.alphabet')">
    <button v-for="{ letter, offset, count } in entries" :key="letter" type="button"
      class="min-h-0 flex-1 text-xs leading-none font-medium text-muted enabled:hover:text-white focus-visible:outline-primary-400 disabled:opacity-30 aria-current:text-primary-400"
      :aria-current="firstVisible >= offset && firstVisible < offset + count ? 'location' : undefined"
      :disabled="!count" @click="emit('jump', offset)">
      {{ letter }}
    </button>
  </nav>
</template>
