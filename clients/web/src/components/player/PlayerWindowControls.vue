<script setup lang="ts">
defineProps<{ isFullscreen: boolean }>();
defineEmits<{ "toggle-fullscreen": []; close: [] }>();
</script>

<template>
  <div class="flex shrink-0 items-center gap-2 text-white">
    <button type="button"
      class="shrink-0 p-1 transition-colors hover:text-primary-400"
      :aria-label="isFullscreen ? $t('player.exit_fullscreen') : $t('player.fullscreen')"
      @click="$emit('toggle-fullscreen')"
    >
      <svg aria-hidden="true" class="size-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.7"
          :d="isFullscreen ? 'M9 5v4H5m10-4v4h4M5 15h4v4m10-4h-4v4' : 'M9 5H5v4m10-4h4v4M5 15v4h4m10-4v4h-4'" />
      </svg>
    </button>
    <button type="button" class="shrink-0 p-1 transition-colors hover:text-primary-400" :aria-label="$t('player.close')" @click="$emit('close')">
      <svg aria-hidden="true" class="size-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
      </svg>
    </button>
  </div>
</template>
