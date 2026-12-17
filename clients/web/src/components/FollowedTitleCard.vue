<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { watchlist, type FollowedCard } from "@/api/client";
import { notifyWatchlistChange } from "@/composables/useWatchlistArrivals";
import { useSharedSeriesStatuses } from "@/composables/useSeriesStatuses";
import SeriesStatusBanner from "./SeriesStatusBanner.vue";
import PosterMenu from "./PosterMenu.vue";
import ItemCard from "./ItemCard.vue";
import CardDetails from "./CardDetails.vue";
import WatchlistButton from "./WatchlistButton.vue";

const props = defineProps<{ title: FollowedCard }>();
const emit = defineEmits<{ changed: [] }>();
const route = useRoute();
const { statusFor, vObserveSeries } = useSharedSeriesStatuses();
const destination = computed(() => ({
  name: "remote-detail",
  params: { kind: props.title.kind, id: props.title.tmdb_id },
  query: { returnTo: route.fullPath },
}));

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
    <template v-if="title.kind === 'series'" #poster>
      <div v-observe-series="title" class="pointer-events-none absolute inset-0 overflow-hidden rounded-sm">
        <SeriesStatusBanner :status="statusFor(title)" />
      </div>
    </template>
  </ItemCard>
  <article v-else class="@container relative min-w-0">
    <div v-observe-series="title" class="group/poster relative">
      <RouterLink class="relative block aspect-2/3 overflow-hidden rounded-sm bg-surface"
        :to="destination" :aria-label="title.title">
        <img v-if="title.poster" :src="title.poster" referrerpolicy="no-referrer" alt="" loading="lazy" class="size-full object-cover" />
        <span v-else class="grid size-full place-items-center p-4 text-center text-sm text-muted">{{ title.title }}</span>
        <SeriesStatusBanner :status="statusFor(title)" />
      </RouterLink>
      <div class="absolute bottom-1 right-1">
        <PosterMenu v-slot="{ dismiss }" :label="$t('common.actions')">
          <WatchlistButton menu :target="title" in-watchlist @updated="dismiss(); emit('changed')" />
        </PosterMenu>
      </div>
    </div>
    <RouterLink :to="destination" class="mt-3 block truncate text-sm font-semibold hover:underline" :title="title.title">{{ title.title }}</RouterLink>
    <CardDetails><span>{{ $t('items.kind.'+title.kind) }}</span><span v-if="title.year">{{ title.year }}</span></CardDetails>
  </article>
</template>
