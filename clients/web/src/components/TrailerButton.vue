<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import type { ItemDetail } from "@/api/client";
import ModalDialog from "@/components/ModalDialog.vue";

const props = defineProps<{ trailer: NonNullable<ItemDetail["trailer"]>; title: string }>();
const { t } = useI18n();
const open = ref(false);
const label = computed(() => t("mediaDetail.trailerTitle", { title: props.title }));
</script>

<template>
  <button v-if="trailer.embed_url" type="button" class="button-icon" :aria-label="t('mediaDetail.playTrailer')" :title="t('mediaDetail.playTrailer')" aria-haspopup="dialog" @click="open = true">
    <svg aria-hidden="true" class="size-6" viewBox="0 0 24 24" fill="currentColor">
      <path fill-rule="evenodd" d="M11 2a10 10 0 1 0 0 20h12v-2h-6A10 10 0 0 0 11 2Zm0 2a2.5 2.5 0 1 1 0 5 2.5 2.5 0 1 1 0-5ZM5.5 9.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 1 1 0-5Zm11 0a2.5 2.5 0 1 1 0 5 2.5 2.5 0 1 1 0-5ZM11 15a2.5 2.5 0 1 1 0 5 2.5 2.5 0 1 1 0-5Zm0-4a1 1 0 1 1 0 2 1 1 0 1 1 0-2Z"/>
    </svg>
  </button>
  <a v-else class="button-icon" :href="trailer.url" target="_blank" rel="noopener noreferrer" :aria-label="t('mediaDetail.openTrailer', { site: trailer.site })" :title="t('mediaDetail.openTrailer', { site: trailer.site })">↗</a>
  <ModalDialog v-if="open && trailer.embed_url" :label="label" width="lg" @close="open = false">
    <iframe :src="trailer.embed_url" :title="label" class="aspect-video w-full rounded-sm bg-black" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>
    <a class="mt-3 inline-block text-sm text-primary-300 hover:underline" :href="trailer.url" target="_blank" rel="noopener noreferrer">
      {{ t("mediaDetail.openTrailer", { site: trailer.site }) }} ↗
    </a>
  </ModalDialog>
</template>
