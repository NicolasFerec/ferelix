<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { reader } from "@/api/client";

const props = defineProps<{ itemId: number; stars?: number | null; title: string }>();
const emit = defineEmits<{ saved: [value: number | null] }>();
const { t, locale } = useI18n();
const preview = ref<number>();
const busy = ref(false);
const failed = ref(false);
const rating = computed(() => Math.round(props.stars ?? 0));
const shown = computed(() => preview.value ?? rating.value);
function label(value: number) {
  return t("reader.stars", { value: value.toLocaleString(locale.value), title: props.title });
}
async function toggleRating(star: number) {
  if (busy.value) return;
  const value = star === rating.value ? null : star;
  busy.value = true;
  failed.value = false;
  try {
    const saved = await reader.rate(props.itemId, value);
    emit("saved", saved);
  } catch {
    failed.value = true;
  } finally {
    busy.value = false;
    preview.value = undefined;
  }
}
</script>

<template>
  <div class="inline-flex items-center gap-1">
    <div role="group" :aria-label="$t('reader.yourRating')" class="relative flex text-amber-400" @mouseleave="preview=undefined" @focusout="preview=undefined">
      <button v-for="n in 5" :key="n" type="button" class="grid size-5 place-items-center focus-visible:outline-2"
        :aria-pressed="rating === n" :aria-label="label(n)" :title="rating === n ? t('reader.clearRating') : label(n)"
        :aria-description="rating === n ? t('reader.clearRating') : undefined" :disabled="busy"
        @mouseenter="preview=n" @focus="preview=n" @click="toggleRating(n)">
        <svg aria-hidden="true" class="size-4" :class="{ 'text-gray-400': shown < n }" viewBox="0 0 24 24"
          stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" :fill="shown >= n ? 'currentColor' : 'none'">
          <path d="M12 2 15 8.6 22 9.5 17 14.5 18.3 22 12 18.3 5.7 22 7 14.5 2 9.5 9 8.6Z" />
        </svg>
      </button>
    </div>
    <span v-if="failed" role="alert" class="text-xs text-red-400">{{ $t('reader.failed') }}</span>
  </div>
</template>
