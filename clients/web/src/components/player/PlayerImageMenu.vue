<script setup lang="ts">
import { computed, ref, useId } from "vue";
import { useI18n } from "vue-i18n";
import { type GammaProfile, MAX_GAMMA, MIN_GAMMA } from "@/composables/usePlayerGamma";

const props = defineProps<{ open: boolean; gamma: number; profile: GammaProfile }>();
const emit = defineEmits<{ toggle: []; change: [value: number] }>();
const { t, locale } = useI18n();
const button = ref<HTMLButtonElement | null>(null);
const id = useId();
const valueLabel = computed(() => props.gamma.toLocaleString(locale.value, {
  minimumFractionDigits: 2, maximumFractionDigits: 2,
}));

// SVG darkens with larger exponents. Mirror the slider around neutral
// while keeping the displayed, stored and rendered exponent unchanged.
function mirror(value: number) {
  return Math.round((2 - value) * 100) / 100;
}

function closeOnEscape() {
  if (props.open) {
    emit("toggle");
    button.value?.focus();
  }
}
</script>

<template>
  <div class="z-50 lg:relative">
    <button ref="button" type="button" :aria-expanded="open" :aria-controls="open ? id : undefined"
      class="flex items-center gap-1.5 sm:px-2 py-1 text-sm transition-colors hover:text-primary-400"
      :class="open || gamma !== 1 ? 'text-primary-400' : 'text-white'" @click.stop="emit('toggle')" @keydown.esc.stop="closeOnEscape">
      <svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
        <circle cx="12" cy="12" r="9" />
        <path d="M12 3a9 9 0 0 1 0 18Z" fill="currentColor" stroke="none" />
      </svg>
      <span class="max-sm:sr-only">{{ t("player.picture.title") }}</span>
    </button>
    <fieldset v-if="open" @click.stop @keydown.esc.stop="closeOnEscape" :id="id" :aria-label="t('player.picture.title')"
      class="absolute right-3 bottom-full mb-6 w-72 min-w-0 max-w-[calc(100vw-1.5rem)] rounded-xl border border-gray-700 bg-gray-900 p-4 text-sm text-white shadow-xl lg:right-0">
      <div class="flex items-center justify-between">
        <label :for="`${id}-gamma`" class="font-semibold">{{ t("player.picture.gamma") }}</label>
        <span class="font-mono tabular-nums text-primary-300">{{ valueLabel }}</span>
      </div>
      <p :id="`${id}-profile`" class="mt-1 text-xs text-gray-300">{{ t(`player.picture.${profile}`) }}</p>
      <input :id="`${id}-gamma`" type="range" :min="MIN_GAMMA" :max="MAX_GAMMA" step="0.01"
        :value="mirror(gamma)" :aria-valuetext="valueLabel" :aria-describedby="`${id}-profile`"
        class="mt-3 block h-6 w-full cursor-pointer accent-primary-500"
        @input="emit('change', mirror(($event.target as HTMLInputElement).valueAsNumber))" />
      <div class="mt-2 flex justify-between text-xs text-gray-300">
        <span>{{ t("player.picture.darker") }}</span>
        <span>{{ t("player.picture.lighter") }}</span>
      </div>
      <div class="mt-3 flex items-center justify-between border-t border-gray-700 pt-3 text-xs">
        <span class="text-gray-300">{{ t(gamma === 1 ? "player.picture.native" : "player.picture.custom") }}</span>
        <button type="button" class="rounded-md bg-gray-700 px-2.5 py-1.5 hover:bg-gray-600 disabled:opacity-50"
          :disabled="gamma === 1" @click="emit('change', 1)">{{ t("player.picture.reset") }}</button>
      </div>
    </fieldset>
  </div>
</template>
