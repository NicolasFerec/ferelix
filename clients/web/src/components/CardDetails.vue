<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { formatRuntime } from "@/services/mediaDisplay";

defineProps<{ expanded?: boolean; duration?: number | null; score?: number | null }>();
const { t, locale } = useI18n();
</script>

<template>
  <p class="card-details flex flex-wrap items-center gap-y-1 overflow-hidden text-muted"
    :class="expanded ? 'text-sm empty:hidden' : 'mt-1 min-h-4 text-xs @max-[170px]:text-[11px]'">
    <slot />
    <span v-if="duration">{{ formatRuntime(duration, t) }}</span>
    <span v-if="score" class="inline-flex items-center gap-1 @max-[170px]:gap-0.5 whitespace-nowrap">
      <img src="/assets/brand/tmdb-compact.svg" alt="TMDB" class="@max-[170px]:w-[18px]" width="22" height="10" />
      {{ (score / 10).toLocaleString(locale, { style: "percent", maximumFractionDigits: 0 }) }}
    </span>
  </p>
</template>

<style scoped>
.card-details {
  --detail-gap: clamp(0.5rem, 20cqi - 1.375rem, 1rem);
  column-gap: var(--detail-gap);
}

/* Clip the leading separator on each new line, including wrapped metadata. */
.card-details > :deep(:is(span, time)) {
  position: relative;
}

.card-details > :deep(:is(span, time))::before {
  content: "";
  position: absolute;
  top: 50%;
  right: calc(100% + var(--detail-gap) / 2);
  width: 2px;
  height: 2px;
  border-radius: 50%;
  background: var(--color-muted, currentColor);
  transform: translate(50%, -50%);
}
</style>
