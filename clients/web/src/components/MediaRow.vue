<script setup lang="ts">
import type { RouteLocationRaw } from "vue-router";
import type { ItemCard as Card, MediaCardInfo } from "@/api/client";
import HorizontalRow from "./HorizontalRow.vue";
import MediaList from "./MediaList.vue";

defineProps<{ displayName: string; titleTo?: RouteLocationRaw; items: Array<MediaCardInfo|Card>; sourceLibraryId?: number | string | null; resumeRow?: boolean; hideWatchActions?: boolean }>();
const emit=defineEmits<{changed:[]}>();
</script>

<template>
  <HorizontalRow :title-to="titleTo" :display-name="displayName" :count="items.length">
      <MediaList :resume-row="resumeRow" v-if="items.length" horizontal :items="items" :source-library-id="sourceLibraryId"
        :hide-watch-actions="hideWatchActions" @changed="emit('changed')" />
      <p v-if="!items.length" class="empty-state w-full">{{ $t('home.noItems') }}</p>
  </HorizontalRow>
</template>
