<script setup lang="ts">
import { computed, nextTick, watch } from "vue";
import { useFloatingDropdown } from "@/composables/useFloatingDropdown";
import DropdownChevron from "./DropdownChevron.vue";
import TrackFlag from "./TrackFlag.vue";
import TrackLabel from "./TrackLabel.vue";
import TranscodeWarning from "./TranscodeWarning.vue";

type DropdownValue = string | number | null;

export interface DropdownOption {
  value: DropdownValue;
  label: string;
  requiresTranscode?: boolean;
  flag?: string;
  technologies?: string[];
  afterLanguage?: boolean;
}

const props = defineProps<{
  id?: string;
  modelValue: DropdownValue;
  options: DropdownOption[];
  disabled?: boolean;
  field?: boolean;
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

// A native modal makes everything outside it inert, including body-level menus.
watch(isOpen, async open => {
  if (!open || !props.field) return;
  await nextTick();
  // Wait for the floating menu height to be applied before scrolling to the selection.
  await nextTick();
  const current = menuRef.value?.querySelector<HTMLElement>('[aria-selected="true"]');
  current?.focus({ preventScroll: true });
  if (current && menuRef.value) {
    menuRef.value.scrollTop = current.offsetTop - (menuRef.value.clientHeight - current.offsetHeight) / 2;
  }
});

function navigate(event: KeyboardEvent) {
  if (!props.field || !menuRef.value) return;
  if (event.key === "Tab") {
    close();
    triggerRef.value?.focus();
    return;
  }
  const options = Array.from(menuRef.value.querySelectorAll<HTMLElement>('[role="option"]'));
  const index = options.indexOf(event.target as HTMLElement);
  let next = index;
  if (event.key === "ArrowDown") next++;
  else if (event.key === "ArrowUp") next--;
  else if (event.key === "Home") next = 0;
  else if (event.key === "End") next = options.length - 1;
  else if (event.key.length === 1 && event.key !== " ") {
    const key = event.key.toLocaleLowerCase();
    next = options.findIndex((_, i) => options[(index + i + 1) % options.length].textContent?.trim().toLocaleLowerCase().startsWith(key));
    if (next < 0) return;
    next = (index + next + 1) % options.length;
  } else return;
  event.preventDefault();
  options[next]?.focus();
}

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
    :class="field ? 'field-input flex items-center gap-1 text-left' : 'dropdown-trigger max-w-[min(42rem,100%)]'"
    :disabled="!canOpen"
    :title="selectedLabel"
    @click="toggle"
    @keydown="onTriggerKeydown"
  >
    <TrackFlag v-if="selected?.flag" :region="selected.flag" class="mr-1" />
    <span class="min-w-0 truncate" :class="{ 'flex-1': field }">
      <TrackLabel :label="selectedLabel" :technologies="selected?.technologies" :after-language="selected?.afterLanguage" />
    </span>
    <TranscodeWarning v-if="selected?.requiresTranscode" />
    <DropdownChevron v-if="canOpen" :open="isOpen" />
  </button>

  <Teleport :to="triggerRef?.closest('dialog') ?? 'body'">
    <div
      v-if="isOpen"
      ref="menuRef"
      role="listbox"
      class="dropdown-select__menu"
      :class="{ 'text-sm': field }"
      :style="menuStyle"
      @keydown="navigate"
      @keydown.esc.stop.prevent="close(); triggerRef?.focus()"
    >
      <button
        v-for="option in options"
        role="option"
        :tabindex="field ? -1 : undefined"
        :aria-selected="option.value === modelValue"
        :key="`${option.value}`"
        type="button"
        class="dropdown-select__option"
        :class="{ 'is-selected': option.value === modelValue }"
        :title="option.label"
        @click="selectOption(option.value)"
      >
        <TrackFlag v-if="option.flag" :region="option.flag" class="mr-2" :class="{ 'max-[520px]:self-start max-[520px]:mt-1.5': option.technologies?.length && option.afterLanguage }" /><span class="min-w-0" :class="option.technologies?.length ? 'whitespace-normal break-words' : 'truncate'">
          <TrackLabel wrap :label="option.label" :technologies="option.technologies" :after-language="option.afterLanguage" />
        </span>
        <TranscodeWarning v-if="option.requiresTranscode" />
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
  display: flex;
  align-items: center;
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
