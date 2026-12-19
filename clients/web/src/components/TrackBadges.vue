<script setup lang="ts">
defineProps<{ technologies?: string[] }>();
</script>

<template>
  <span v-for="name in technologies" :key="name" role="img" :aria-label="name" :title="name"
    class="track-mark" :class="{ hdr: name.startsWith('HDR') || name === 'HLG' }">
    <svg v-if="name.startsWith('Dolby ')" viewBox="0 0 25 14" width="16" height="10" aria-hidden="true" fill="currentColor">
      <path d="M0 0h4a7 7 0 0 1 0 14H0zM25 0h-4a7 7 0 0 0 0 14h4z"/>
    </svg>
    {{ name.replace(/^Dolby /, "").toUpperCase() }}
  </span>
</template>

<style scoped>
.track-mark {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 3px;
  margin-inline-start: 0.55rem;
  vertical-align: middle;
  color: inherit;
  font: inherit;
  font-weight: 800;
  letter-spacing: 0;
  white-space: nowrap;
}
.track-mark svg { height: 1cap; width: auto; }
.hdr { font-style: italic; }
</style>
