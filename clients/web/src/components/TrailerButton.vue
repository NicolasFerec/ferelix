<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";
import type { ItemDetail } from "@/api/client";
import TrailerPlayer from "@/components/TrailerPlayer.vue";

const props = defineProps<{ trailer: NonNullable<ItemDetail["trailer"]>; title: string; labeled?: boolean }>();
const { t } = useI18n();
const open = ref(false);
const trigger = useTemplateRef<HTMLButtonElement>("trigger");
function close() {
  open.value = false;
  void nextTick(() => trigger.value?.focus({ preventScroll: true }));
}
const label = computed(() => t("mediaDetail.trailerTitle", { title: props.title }));
</script>

<template>
  <button ref="trigger" v-if="'media_file_id' in trailer || trailer.embed_url" type="button" :class="labeled ? 'button-secondary' : 'button-icon'" :aria-label="t('mediaDetail.playTrailer')" :title="t('mediaDetail.playTrailer')" aria-haspopup="dialog" @click="open = true">
    <svg aria-hidden="true" class="size-6" viewBox="0 0 24 24" fill="currentColor">
      <path fill-rule="evenodd" d="M11 2a10 10 0 1 0 0 20h12v-2h-6A10 10 0 0 0 11 2Zm0 2a2.5 2.5 0 1 1 0 5 2.5 2.5 0 1 1 0-5ZM5.5 9.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 1 1 0-5Zm11 0a2.5 2.5 0 1 1 0 5 2.5 2.5 0 1 1 0-5ZM11 15a2.5 2.5 0 1 1 0 5 2.5 2.5 0 1 1 0-5Zm0-4a1 1 0 1 1 0 2 1 1 0 1 1 0-2Z"/>
    </svg>
    <span v-if="labeled">{{ t("mediaDetail.playTrailer") }}</span>
  </button>
  <a v-else :class="labeled ? 'button-secondary' : 'button-icon'" :href="trailer.url" target="_blank" rel="noopener noreferrer" :aria-label="t('mediaDetail.openTrailer', { site: trailer.site })" :title="t('mediaDetail.openTrailer', { site: trailer.site })">↗<span v-if="labeled">{{ t("mediaDetail.playTrailer") }}</span></a>
  <TrailerPlayer v-if="open" :key="'media_file_id' in trailer ? trailer.media_file_id : trailer.url" :trailer="trailer" :label="label" @close="close" />
</template>
