<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import type { RouteLocationRaw } from "vue-router";

const props = defineProps<{displayName:string; count:number; titleTo?:RouteLocationRaw}>();
const scroller = ref<HTMLElement | null>(null);
const canPrevious = ref(false);
const canNext = ref(false);
let observer: ResizeObserver | undefined;
function updateArrows() {
  const element = scroller.value;
  if (!element) return;
  canPrevious.value = element.scrollLeft > 1;
  canNext.value = element.scrollLeft < element.scrollWidth - element.clientWidth - 2;
}
function scroll(direction: number) {
  const element = scroller.value;
  element?.scrollBy({ left: direction * element.clientWidth * .8, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
}
onMounted(() => { observer = new ResizeObserver(updateArrows); if (scroller.value) observer.observe(scroller.value); updateArrows(); });
onUnmounted(() => observer?.disconnect());
watch(() => props.count, async () => { await nextTick(); updateArrows(); });
</script>

<template>
  <section class="mb-5" :aria-label="displayName">
    <div class="shelf-heading mb-2.5 flex items-center justify-between gap-2 sm:gap-4">
      <h2 class="text-lg font-semibold leading-[1.375rem] tracking-tight sm:text-xl">
        <RouterLink v-if="titleTo" :to="titleTo" class="inline-flex items-center gap-2 hover:text-primary-300">
          {{ displayName }}
          <svg aria-hidden="true" class="size-4" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2"><path d="m6 3 5 5-5 5" /></svg>
        </RouterLink>
        <template v-else>{{ displayName }}</template>
      </h2>
      <div v-show="canPrevious || canNext" class="flex">
        <button
          v-for="direction in [-1, 1]"
          :key="direction"
          type="button"
          :disabled="direction === -1 ? !canPrevious : !canNext"
          :aria-label="direction === -1 ? $t('common.previous') : $t('common.next')"
          class="flex h-9 w-7 items-center justify-center rounded-sm text-gray-400 transition-colors enabled:cursor-pointer enabled:hover:text-white focus-visible:outline-2 focus-visible:outline-primary-400 disabled:opacity-20 [@media(pointer:coarse)]:size-11"
          @click="scroll(direction)"
        >
          <svg aria-hidden="true" class="size-6" :class="{ 'rotate-180': direction === -1 }"
            viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="m8 4 8 8-8 8" />
          </svg>
        </button>
      </div>
    </div>
    <div ref="scroller" class="shelf-strip -mx-1 px-1 ferelix-hide-scrollbar snap-x scroll-px-1 overflow-x-auto" @scroll.passive="updateArrows">
      <slot />
    </div>
  </section>
</template>
