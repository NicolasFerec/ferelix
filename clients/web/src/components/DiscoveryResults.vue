<script setup lang="ts">
import { useRoute } from "vue-router";
import type { reader } from "@/api/client";
import CardDetails from "./CardDetails.vue";

type Hit = NonNullable<Awaited<ReturnType<typeof reader.discover>>["results"]>[number];
defineProps<{ results: Exclude<Hit, { kind: "person" }>[] }>();
const route = useRoute();
</script>

<template>
  <RouterLink v-for="hit in results" :key="hit.kind + hit.id" class="group @container min-w-0"
    :to="{ name: 'remote-detail', params: { kind: hit.kind, id: hit.id }, query: { returnTo: route.fullPath } }">
    <div class="grid aspect-2/3 place-items-center overflow-hidden rounded-sm bg-surface">
      <img v-if="hit.poster" :src="hit.poster"
        alt="" referrerpolicy="no-referrer" loading="lazy" class="size-full object-cover" />
      <span v-else class="p-4 text-center text-sm text-muted">{{ hit.title }}</span>
    </div>
    <h3 class="mt-3 truncate text-sm font-semibold group-hover:underline underline-offset-4" :title="hit.title">
      {{ hit.title }}
    </h3>
    <CardDetails :score="hit.tmdb_score">
      <span>{{ $t('items.kind.' + hit.kind) }}</span><span v-if="hit.year">{{ hit.year }}</span>
    </CardDetails>
  </RouterLink>
</template>
