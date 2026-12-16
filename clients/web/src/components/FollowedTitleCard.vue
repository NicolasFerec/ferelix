<script setup lang="ts">
import { useRoute } from "vue-router";
import { watchlist, type FollowedCard } from "@/api/client";
import { notifyWatchlistChange } from "@/composables/useWatchlistArrivals";
import ItemCard from "./ItemCard.vue";
import CardDetails from "./CardDetails.vue";
import WatchlistButton from "./WatchlistButton.vue";

const props = defineProps<{ title: FollowedCard }>();
const emit = defineEmits<{ changed: [] }>();
const route = useRoute();

async function opened() {
  if (!props.title.new_arrival) return;
  try {
    await watchlist.acknowledge(props.title);
    notifyWatchlistChange();
  } catch {
    // Keep the notification unread if the server could not confirm it.
  }
}
</script>

<template>
  <ItemCard v-if="title.item" :item="title.item" :return-to="route.fullPath" @opened="opened" @changed="emit('changed')">
    <template #poster>
      <WatchlistButton class="absolute left-2 top-2 z-10 opacity-0 transition-opacity group-hover/poster:opacity-100 focus-within:opacity-100 [@media(hover:none)]:opacity-100"
        :target="title" in-watchlist @updated="emit('changed')" />
    </template>
  </ItemCard>
  <article v-else class="@container relative min-w-0">
    <RouterLink class="group block rounded-sm"
      :to="{name: 'remote-detail', params: {kind: title.kind, id: title.tmdb_id}, query: {returnTo: route.fullPath}}">
      <div class="relative aspect-2/3 overflow-hidden rounded-sm bg-surface">
        <img v-if="title.poster" :src="title.poster" referrerpolicy="no-referrer" alt="" loading="lazy" class="size-full object-cover" />
        <span v-else class="grid size-full place-items-center p-4 text-center text-sm text-muted">{{ title.title }}</span>
        <span class="absolute inset-x-0 bottom-0 bg-black/80 py-1.5 text-center text-xs font-semibold text-gray-100">
          {{ $t('reader.unavailable') }}
        </span>
      </div>
      <h3 class="mt-3 truncate pr-12 text-sm font-semibold group-hover:underline" :title="title.title">{{ title.title }}</h3>
      <CardDetails class="pr-12"><span>{{ $t('items.kind.'+title.kind) }}</span><span v-if="title.year">{{ title.year }}</span></CardDetails>
    </RouterLink>
    <WatchlistButton class="absolute bottom-0 right-0" :target="title" in-watchlist @updated="emit('changed')" />
  </article>
</template>
