<script setup lang="ts">
import SeriesStatusBanner from "@/components/SeriesStatusBanner.vue";
import { useFilmographyStatuses } from "@/composables/useFilmographyStatuses";
import { computed } from "vue";
import { useRoute } from "vue-router";
import { useI18n } from "vue-i18n";
import { reader, type PersonDetail } from "@/api/client";
import MediaList from "./MediaList.vue";
import CardDetails from "./CardDetails.vue";
import HorizontalRow from "./HorizontalRow.vue";

const props = defineProps<{ person: PersonDetail }>();
const emit = defineEmits<{ changed: [] }>();
const { t, te } = useI18n();
const route = useRoute();
const { statusFor, vObserveSeries } = useFilmographyStatuses();
const groups = ["cast", "crew"] as const;

function roleLabel(group: string, roles: string[]) {
  if (group === "cast") return roles.join(", ");
  const labels = roles.map(role => {
    const key = "reader.jobs." + role;
    return te(key) ? t(key) : role;
  });
  return [...new Set(labels)].join(", ");
}

const available = computed(() => {
  const works = new Map(props.person.works.map(work => [work.item_id, work]));
  const labels = new Map<number, string>();
  const items = props.person.available.map(item => {
    const work = works.get(item.id);
    const label = groups.map(group => roleLabel(group, work?.credits?.[group] ?? [])).filter(Boolean).join(", ");
    if (label) labels.set(item.id, label);
    return { ...item, tmdb_score: item.tmdb_score ?? work?.tmdb_score };
  });
  return { items, labels, works };
});

const sections = computed(() => {
  const local = new Map(props.person.available.map(item => [item.id, item.poster_url]));
  return groups.map(group => {
    const cards = props.person.works.flatMap(work => {
      if (work.available_only) return [];
      const roles = work.credits?.[group];
      if (!roles) return [];
      const poster = (work.item_id && local.get(work.item_id)) || work.poster?.replace("/t/p/w185/", "/t/p/w342/");
      const [source, kind, id] = work.key.split(":");
      const localId = work.item_id ?? (source === "local" ? id : undefined);
      const to = localId
        ? `/items/${localId}`
        : { name: "remote-detail", params: { kind, id }, query: { returnTo: route?.fullPath } };
      return [{ work, to, poster: poster ? reader.posterUrl(poster) : undefined, label: roleLabel(group, roles) }];
    });
    return { group, cards };
  }).filter(row => row.cards.length);
});
</script>

<template>
  <HorizontalRow v-if="available.items.length" :display-name="$t('reader.available')" :count="available.items.length">
    <MediaList horizontal show-kind :items="available.items" @changed="emit('changed')">
      <template #poster="{ item }">
        <div v-if="item.kind === 'series'" v-observe-series="available.works.get(item.id)" class="pointer-events-none absolute inset-0 overflow-hidden rounded-sm group-hover/poster:opacity-0 group-focus-within/poster:opacity-0" :class="{ 'mb-1.5': item.resume_active && item.progress_percent > 0 }">
          <SeriesStatusBanner :status="statusFor(available.works.get(item.id))" />
        </div>
      </template>
      <template #caption="{ item }">
        <p v-if="available.labels.has(item.id)" :title="available.labels.get(item.id)" class="mt-1 line-clamp-2 text-xs text-muted">{{ available.labels.get(item.id) }}</p>
      </template>
    </MediaList>
  </HorizontalRow>
  <section v-for="{ group, cards } in sections" :key="group" :aria-labelledby="'filmography-' + group">
    <h2 :id="'filmography-' + group" class="mb-4 text-xl font-semibold tracking-tight">{{ $t('reader.creditGroups.' + group) }}</h2>
    <div class="grid poster-grid">
      <RouterLink v-for="{work, to, poster, label} in cards" :key="work.key"
        :to="to"
        class="group/work @container block min-w-0 rounded-sm">
        <div v-observe-series="work" class="relative aspect-2/3 overflow-hidden rounded-sm bg-surface">
          <img v-if="poster" :src="poster" referrerpolicy="no-referrer" loading="lazy" alt="" class="size-full object-cover" />
          <span v-else class="grid size-full place-items-center p-4 text-center text-sm text-muted">{{ work.title }}</span>
          <SeriesStatusBanner :status="statusFor(work)" />
          <span v-if="work.item_id" :class="work.key.includes(':series:') ? 'top-0' : 'bottom-0'" class="absolute inset-x-0 bg-black/75 py-1 text-center text-xs font-semibold">{{ $t('reader.onServer') }}</span>
        </div>
        <h3 class="mt-3 truncate text-sm font-semibold text-gray-100 underline-offset-4 group-hover/work:underline group-focus-visible/work:underline" :title="work.title">{{ work.title }}</h3>
        <CardDetails :score="work.tmdb_score">
          <span>{{ t('items.kind.' + work.key.split(':')[1]) }}</span>
          <span v-if="work.year">{{ work.year }}</span>
        </CardDetails>
        <p v-if="label" :title="label" class="mt-1 line-clamp-2 text-xs text-muted">{{ label }}</p>
      </RouterLink>
    </div>
  </section>
</template>
