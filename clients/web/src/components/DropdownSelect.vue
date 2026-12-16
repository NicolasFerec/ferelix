<script setup lang="ts">
import DropdownChevron from "./DropdownChevron.vue";
import TrackFlag from "./TrackFlag.vue";
import TranscodeWarning from "./TranscodeWarning.vue";
import { computed } from "vue";
import { useFloatingDropdown } from "@/composables/useFloatingDropdown";

type DropdownValue = string | number | null;

export interface DropdownOption {
  value: DropdownValue;
  label: string;
  requiresTranscode?: boolean;
  flag?: string;
}

const props = defineProps<{
  id?: string;
  modelValue: DropdownValue;
  options: DropdownOption[];
  disabled?: boolean;
}>();

const emit = defineEmits<{
  "update:modelValue": [value: DropdownValue];
}>();

const selected = computed(() => props.options.find(option => option.value === props.modelValue));
const selectedLabel = computed(() => selected.value?.label || "");

const canOpen = computed(() => !props.disabled && props.options.length > 1);
const { isOpen, triggerRef, menuRef, menuStyle, toggle, close, onTriggerKeydown } = useFloatingDropdown({
  canOpen: () => canOpen.value,
});

function selectOption(value: DropdownValue): void {
  emit("update:modelValue", value);
  close();
  triggerRef.value?.focus();
}
</script>

<template>
  <button
    :id="id"
    ref="triggerRef"
    :aria-expanded="isOpen"
    aria-haspopup="listbox"
    type="button"
    class="dropdown-trigger max-w-[min(42rem,100%)]"
    :disabled="!canOpen"
    :title="selectedLabel"
    @click="toggle"
    @keydown="onTriggerKeydown"
  >
    <TrackFlag v-if="selected?.flag" :region="selected.flag" class="mr-1" />
    <span class="min-w-0 truncate">{{ selectedLabel }}</span>
    <TranscodeWarning v-if="selected?.requiresTranscode" />
    <DropdownChevron v-if="canOpen" :open="isOpen" />
  </button>

  <Teleport to="body">
    <div
      v-if="isOpen"
      ref="menuRef"
      role="listbox"
      class="dropdown-select__menu"
      :style="menuStyle"
      @keydown.esc.stop.prevent="close"
    >
      <button
        v-for="option in options"
        role="option"
        :aria-selected="option.value === modelValue"
        :key="`${option.value}`"
        type="button"
        class="dropdown-select__option"
        :class="{ 'is-selected': option.value === modelValue }"
        :title="option.label"
        @click="selectOption(option.value)"
      >
        <TrackFlag v-if="option.flag" :region="option.flag" class="mr-2" />{{ option.label }} <TranscodeWarning v-if="option.requiresTranscode" />
      </button>
    </div>
  </Teleport>
</template>

<style scoped>
.dropdown-select__menu {
  position: fixed;
  z-index: 1000;
  width: max-content;
  overflow-x: hidden;
  overflow-y: auto;
  border-radius: var(--ui-radius);
  border: 1px solid rgb(55 65 81);
  background-color: rgb(17 24 39);
  box-shadow: 0 16px 36px rgba(0, 0, 0, 0.34);
}

.dropdown-select__option {
  display: block;
  width: 100%;
  overflow: hidden;
  padding: 0.32rem 1.75rem 0.32rem 0.5rem;
  color: rgb(229 231 235);
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dropdown-select__option:hover,
.dropdown-select__option:focus,
.dropdown-select__option.is-selected {
  background-color: rgb(37 99 235);
  color: white;
}
</style>
