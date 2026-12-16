<script setup lang="ts">
defineProps<{ open: boolean }>();
</script>

<template>
  <svg aria-hidden="true" class="size-4 shrink-0 text-gray-400" :class="{ 'rotate-180': open }" viewBox="0 0 20 20" fill="none" stroke="currentColor">
    <path d="m6 8 4 4 4-4" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
  </svg>
</template>
