<script setup lang="ts">
defineProps<{ kind: "video" | "audio" | "subtitle" }>();
</script>

<template>
  <svg aria-hidden="true" v-if="kind === 'audio'" fill="currentColor" viewBox="0 0 20 20">
    <path fill-rule="evenodd" d="M9.383 3.076A1 1 0 0110 4v12a1 1 0 01-1.617.793L4.383 13H2a1 1 0 01-1-1V8a1 1 0 011-1h2.383l4-3.793a1 1 0 011.617.793zM14.657 2.929a1 1 0 011.414 0A9.972 9.972 0 0119 10a9.972 9.972 0 01-2.929 7.071 1 1 0 01-1.414-1.414A7.971 7.971 0 0017 10c0-2.21-.894-4.208-2.343-5.657a1 1 0 010-1.414zm-2.829 2.828a1 1 0 011.415 0A5.983 5.983 0 0115 10a5.984 5.984 0 01-1.757 4.243 1 1 0 01-1.415-1.415A3.984 3.984 0 0013 10a3.983 3.983 0 00-1.172-2.828 1 1 0 010-1.415z" clip-rule="evenodd" />
  </svg>
  <svg v-else aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" viewBox="0 0 20 20">
    <template v-if="kind === 'video'">
      <rect x="1.5" y="3" width="17" height="11.5" rx="2" />
      <path d="M7 17.5h6" />
    </template>
    <template v-else>
      <rect x="1.5" y="3" width="17" height="14" rx="2" />
      <path d="M5 10h2m3 0h5M5 13h6m3 0h1" />
    </template>
  </svg>
</template>
