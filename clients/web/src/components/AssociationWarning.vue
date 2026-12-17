<script setup lang="ts">
import { ref } from "vue";
import MetadataEditor from "@/components/MetadataEditor.vue";
import { useUser } from "@/composables/useUser";

defineProps<{ itemId: number; durationSeconds?: number | null }>();
const emit = defineEmits<{ changed: [] }>();
const { isAdmin } = useUser();
const open = ref(false);

function changed() {
  open.value = false;
  emit("changed");
}
</script>

<template>
  <template v-if="isAdmin">
    <button type="button" class="absolute right-2 top-2 group-has-[.poster-banner]/card:top-10 grid size-8 place-items-center rounded-full bg-black/85 text-amber-300 shadow-md hover:bg-black focus-visible:ring-2"
      :aria-label="$t('metadata.associationProblem')" :title="$t('metadata.associationProblem')" aria-haspopup="dialog" @click="open = true">
      <svg aria-hidden="true" viewBox="0 0 24 24" class="size-5" fill="currentColor">
        <path d="M10.3 3.8a2 2 0 0 1 3.4 0l9 15.2A2 2 0 0 1 21 22H3a2 2 0 0 1-1.7-3z"/>
        <path d="M12 9v5m0 3v.2" stroke="black" stroke-width="2.2" stroke-linecap="round"/>
      </svg>
    </button>
    <MetadataEditor v-if="open" :item-id="itemId" :duration-seconds="durationSeconds" association @close="open = false" @saved="changed" @associated="changed" />
  </template>
</template>
