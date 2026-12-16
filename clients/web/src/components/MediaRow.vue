<script setup lang="ts">
import HorizontalRow from "./HorizontalRow.vue";
import type { ItemCard as Card, MediaCardInfo } from "@/api/client";
import ItemCard from "./ItemCard.vue";
import MediaCard from "./MediaCard.vue";

defineProps<{ displayName: string; items: Array<MediaCardInfo|Card>; sourceLibraryId?: number | string | null; hideWatchActions?: boolean }>();
const emit=defineEmits<{changed:[]}>();
</script>

<template>
  <HorizontalRow :display-name="displayName" :count="items.length">
      <div v-for="item in items" :key="item.id" class="w-[150px] shrink-0 snap-start sm:w-[180px]"><ItemCard v-if="'kind' in item" :item="item" :return-to="$route?.fullPath" :hide-watch-actions="hideWatchActions" @changed="emit('changed')" /><MediaCard v-else :media-file="item" :source-library-id="sourceLibraryId" :return-to="$route?.fullPath" :hide-watch-actions="hideWatchActions" @changed="emit('changed')" /></div>
      <p v-if="!items.length" class="empty-state w-full">{{ $t('home.noItems') }}</p>
  </HorizontalRow>
</template>
