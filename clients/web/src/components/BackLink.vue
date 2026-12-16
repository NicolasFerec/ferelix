<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import { backDestination, navigateBack } from "@/services/backNavigation";

const props = defineProps<{ fallback?: string }>();
const route = useRoute();
const router = useRouter();
const destination = computed(() => backDestination(route, router?.options.history.state.back, props.fallback));

function goBack(event: MouseEvent) {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  navigateBack(router, destination.value);
}
</script>

<template>
  <RouterLink :to="destination" replace @click.capture="goBack"
    class="inline-flex min-h-10 items-center gap-2 rounded-sm text-sm font-medium text-gray-300 transition-colors hover:text-white focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-white">
    <svg aria-hidden="true" class="size-5"
      viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M20 12H4m7-7-7 7 7 7" />
    </svg>
    {{ $t('common.back') }}
  </RouterLink>
</template>
