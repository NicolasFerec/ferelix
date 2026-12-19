<script setup lang="ts">
import { computed, nextTick } from "vue";
import type { LibrarySort } from "@/api/client";
import DropdownChevron from "@/components/DropdownChevron.vue";
import { sorts } from "@/composables/useCatalogueFilters";
import { useFloatingDropdown } from "@/composables/useFloatingDropdown";

const props = defineProps<{ options?: readonly (typeof sorts)[number][] }>();
const emit = defineEmits<{ reshuffle: [] }>();
const sort = defineModel<LibrarySort>({ default: "title" });
const current = computed(() => (props.options ?? sorts).find(option => option.forward === sort.value || option.reverse === sort.value) ?? sorts[0]);
const descending = computed(() => current.value.desc === sort.value);
const direction = computed(() => descending.value ? "library.descending" : "library.ascending");
const { isOpen, triggerRef, menuRef, menuStyle, open, close } = useFloatingDropdown();

async function show() {
  open();
  await nextTick();
  menuRef.value?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus({ preventScroll: true });
}

function dismiss() {
  close();
  triggerRef.value?.focus({ preventScroll: true });
}

function choose(option: typeof sorts[number]) {
  if (option.forward === "random" && sort.value === "random") emit("reshuffle");
  else sort.value = sort.value === option.forward ? option.reverse : option.forward;
  dismiss();
}

function move(step: number) {
  const buttons = menuRef.value?.querySelectorAll("button");
  if (!buttons?.length) return;
  const index = Array.from(buttons).findIndex(button => button === document.activeElement);
  buttons[(index + step + buttons.length) % buttons.length].focus();
}
</script>

<template>
  <div class="inline-flex items-center gap-2 text-sm text-muted">
    {{ $t('library.sortBy') }}
    <button ref="triggerRef" type="button" aria-haspopup="menu" :aria-expanded="isOpen"
      :aria-label="[$t('library.sortBy'), $t(current.label), sort === 'random' ? '' : $t(direction)].filter(Boolean).join(' ')"
      class="dropdown-trigger"
      @click="isOpen ? dismiss() : show()" @keydown.down.prevent="show" @keydown.up.prevent="show">
      {{ $t(current.label) }}
      <DropdownChevron :open="isOpen" />
    </button>
    <div v-if="isOpen" ref="menuRef" role="menu" :aria-label="$t('library.sortBy')" :style="menuStyle"
      class="fixed z-50 w-max overflow-auto rounded-md border border-outline bg-surface-raised p-1 shadow-xl"
      @keydown.esc.stop.prevent="dismiss" @keydown.down.prevent="move(1)" @keydown.up.prevent="move(-1)"
      @keydown.tab="dismiss">
      <button v-for="option in props.options ?? sorts" :key="option.forward" type="button" role="menuitemradio" tabindex="-1"
        :aria-checked="option === current" class="flex w-full items-center justify-between gap-6 rounded-sm px-3 py-2 text-left hover:bg-white/5 focus-visible:bg-white/10 aria-checked:text-primary-300"
        @click="choose(option)">
        {{ $t(option.label) }}
        <template v-if="option === current">
          <svg v-if="sort === 'random'" aria-hidden="true" class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m3 6h3c5 0 7 12 12 12h3m-3-3 3 3-3 3M3 18h3c2 0 3-2 4-3m4-6c1-1 2-3 4-3h3m-3-3 3 3-3 3"/></svg>
          <template v-else>
          <span class="sr-only">{{ $t(direction) }}</span>
          <svg aria-hidden="true" class="size-4" :class="{ 'rotate-180': descending }" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20V4m-7 7 7-7 7 7"/></svg>
          </template>
        </template>
      </button>
    </div>
  </div>
</template>
