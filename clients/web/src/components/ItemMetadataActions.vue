<script setup lang="ts">
import { nextTick, ref, useId } from "vue";
import { useFloatingDropdown } from "@/composables/useFloatingDropdown";
import MetadataActionList, { type MetadataActionItem } from "./MetadataActionList.vue";

defineProps<{ item: MetadataActionItem }>();
const emit = defineEmits<{ associate: []; queued: []; detached: [] }>();
const menuId = useId();
const pending = ref(false);
const refreshError = ref("");
const { isOpen, triggerRef, menuRef, menuStyle, toggle, close } = useFloatingDropdown();

function dismissMenu() {
  close();
  triggerRef.value?.focus({ preventScroll: true });
}

async function toggleMenu() {
  refreshError.value = "";
  toggle();
  if (isOpen.value) {
    await nextTick();
    menuRef.value?.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus({ preventScroll: true });
  }
}

function onMenuFocusOut(event: FocusEvent) {
  if (event.relatedTarget instanceof Node && !menuRef.value?.contains(event.relatedTarget) && event.relatedTarget !== triggerRef.value) close();
}

</script>

<template>
  <div class="relative">
    <button ref="triggerRef" type="button" class="button-icon" :aria-label="$t('metadata.actions')" :title="$t('metadata.actions')" :aria-controls="isOpen ? menuId : undefined" :aria-expanded="isOpen" :disabled="pending" @click="toggleMenu" @keydown.down.prevent="!isOpen && toggleMenu()">
      <svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="2" /><circle cx="12" cy="12" r="2" /><circle cx="19" cy="12" r="2" /></svg>
    </button>
    <Teleport to="body">
      <fieldset v-show="isOpen" :id="menuId" ref="menuRef" :style="menuStyle" class="fixed min-w-0 z-[70] w-64 overflow-auto rounded-sm border border-outline bg-surface p-1 shadow-xl" @keydown.esc.stop.prevent="dismissMenu" @focusout="onMenuFocusOut">
        <MetadataActionList :item="item" :open="isOpen" v-model:pending="pending"
          @dismiss="dismissMenu" @associate="emit('associate')" @detached="emit('detached')"
          @queued="emit('queued')" @failed="refreshError=$event" />
      </fieldset>
    </Teleport>
    <p v-if="refreshError" role="alert" class="absolute top-full z-10 mt-2 w-64 rounded-sm border border-outline bg-surface p-3 text-xs text-red-200 shadow-lg">{{ refreshError }}</p>
  </div>
</template>
