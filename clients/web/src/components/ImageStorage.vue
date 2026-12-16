<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { settings } from "@/api/client";

const { t, locale } = useI18n();
const usage = ref<Awaited<ReturnType<typeof settings.getImageUsage>>>();
const failed = ref(false);
const total = computed(() => usage.value ? usage.value.artwork_bytes + usage.value.thumbnail_bytes : 0);

function size(bytes: number) {
  const scale = bytes >= 1e9 ? 3 : bytes >= 1e6 ? 2 : bytes >= 1000 ? 1 : 0;
  return new Intl.NumberFormat(locale.value, {
    style: "unit", unit: ["byte", "kilobyte", "megabyte", "gigabyte"][scale], maximumFractionDigits: 1,
  }).format(bytes / 1000 ** scale);
}

async function measure() {
  failed.value = false;
  try {
    usage.value = await settings.getImageUsage();
  } catch {
    failed.value = true;
  }
}
onMounted(measure);
</script>

<template>
  <section class="surface-panel p-5 sm:p-6" aria-live="polite">
    <div class="flex items-baseline justify-between gap-4">
      <h3 class="text-xl font-semibold text-white">{{ t("settings.libraryScanner.storage") }}</h3>
      <strong v-if="usage" class="whitespace-nowrap tabular-nums text-white">{{ size(total) }}</strong>
    </div>
    <template v-if="usage">
      <div v-if="total" class="my-4 h-2 overflow-hidden rounded-full bg-sky-400" aria-hidden="true">
        <div class="h-full bg-violet-400" :style="{ width: usage.artwork_bytes / total * 100 + '%' }" />
      </div>
      <dl class="my-3 flex flex-wrap gap-x-6 gap-y-2 text-sm text-gray-300">
        <div v-for="kind in (['artwork', 'thumbnails'] as const)" :key="kind" class="flex items-center gap-2">
          <dt class="flex items-center gap-2">
            <span class="size-2 rounded-full" :class="kind === 'artwork' ? 'bg-violet-400' : 'bg-sky-400'" />
            {{ t('settings.libraryScanner.' + kind) }}
          </dt>
          <dd class="tabular-nums text-white">{{ size(kind === 'artwork' ? usage.artwork_bytes : usage.thumbnail_bytes) }}</dd>
        </div>
      </dl>
      <p class="text-xs text-gray-400">{{ t("settings.libraryScanner.storageHelp") }}</p>
    </template>
    <p v-else-if="failed" class="mt-3 text-sm text-gray-400">
      {{ t("settings.libraryScanner.storageError") }}
      <button type="button" class="ml-2 text-white underline" @click="measure">{{ t("settings.libraryScanner.retry") }}</button>
    </p>
    <p v-else class="mt-3 text-sm text-gray-400">{{ t("settings.libraryScanner.measuring") }}</p>
  </section>
</template>
