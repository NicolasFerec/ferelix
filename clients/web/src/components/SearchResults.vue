<script lang="ts">
import { type ItemCard, items, reader } from "@/api/client";

type Results = Awaited<ReturnType<typeof reader.discover>>;
interface SearchSnapshot {
  key: string;
  top: number;
  local: ItemCard[];
  offset: number;
  moreLocal: boolean;
  remote: Results;
  next: number;
}

// Keep only the last search, so browser Back can restore scroll before the network responds.
let lastSearch: SearchSnapshot | undefined;
</script>

<script setup lang="ts">
import LoadingSkeleton from "./LoadingSkeleton.vue";
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { useRouter } from "vue-router";
import { useCatalogueRefresh } from "@/composables/useActivity";
import { useInfiniteGrid } from "@/composables/useInfiniteGrid";
import { useUser } from "@/composables/useUser";
import DiscoveryResults from "./DiscoveryResults.vue";
import HorizontalRow from "./HorizontalRow.vue";
import MediaList from "./MediaList.vue";

const props = defineProps<{ query: string; language: string; page: number }>();
const { user } = useUser();
const router = useRouter();
const key = JSON.stringify([user.value?.id, props.query, props.language, props.page]);
const saved = lastSearch?.key === key ? lastSearch : undefined;
lastSearch = undefined;
const controller = new AbortController();
const { signal } = controller;
const start = (props.page - 1) * 48;
const local = shallowRef<ItemCard[]>(saved?.local ?? []);
const remote = shallowRef<Results>(saved?.remote ?? { has_more: props.page <= 500, offline: false });
const moreLocal = ref(saved?.moreLocal ?? true);
let offset = saved?.offset ?? start;
let next = saved?.next ?? props.page;
// Do not insert a late local section above results the user may already be browsing.
const firstLocalPending = ref(!saved);
const localBusy = ref(false);
const remoteBusy = ref(false);
const localFailed = ref(false);
const remoteFailed = ref(false);
const { grid: localGrid, sentinel: localEnd, visible: localCards, columns } = useInfiniteGrid(local, moreLocal, loadLocal);
const people = computed(() => remote.value.results?.filter(hit => hit.kind === "person") ?? []);
const titles = computed(() => remote.value.results?.filter(hit => hit.kind !== "person") ?? []);
const canLoadRemote = computed(() => remote.value.has_more && !remoteBusy.value && !remoteFailed.value);
const { grid: remoteGrid, sentinel: remoteEnd, visible: remoteCards } = useInfiniteGrid(
  titles, computed(() => remote.value.has_more), loadRemote,
);
const empty = computed(() => !local.value.length && !remote.value.results?.length);

function appendUnique<T>(current: T[] = [], incoming: T[] = [], identify: (item: T) => string | number) {
  const values = new Map(current.map(item => [identify(item), item]));
  for (const item of incoming) values.set(identify(item), item);
  return [...values.values()];
}

async function loadLocal(refresh = false) {
  if (localBusy.value || signal.aborted) return;
  localBusy.value = true;
  localFailed.value = false;
  try {
    let cursor = refresh ? start : offset;
    let results = refresh ? [] : local.value;
    let more = false;
    do {
      // One extra record detects the end without an additional request.
      const size = Math.max(columns.value, Math.floor(48 / columns.value) * columns.value);
      const cards = await items.list({ q: props.query, available_titles: true, skip: cursor, limit: size + 1 }, signal);
      signal.throwIfAborted();
      results = appendUnique(results, cards.slice(0, size), item => item.id);
      cursor += size;
      more = cards.length > size;
    } while (more && cursor < offset);
    local.value = results;
    offset = cursor;
    moreLocal.value = more;
  } catch {
    if (!signal.aborted) localFailed.value = true;
  } finally {
    localBusy.value = false;
    firstLocalPending.value = false;
  }
}

async function loadRemote() {
  if (remoteBusy.value || signal.aborted || !remote.value.has_more) return;
  remoteBusy.value = true;
  remoteFailed.value = false;
  try {
    const data = await reader.discover(props.query, props.language, next, signal);
    if (signal.aborted) return;
    if (data.offline) {
      remoteFailed.value = true;
      return;
    }
    remote.value = {
      ...data,
      results: appendUnique(remote.value.results, data.results, hit => hit.kind + hit.id),
    };
    next++;
  } catch {
    if (!signal.aborted) remoteFailed.value = true;
  } finally {
    remoteBusy.value = false;
  }
}

useCatalogueRefresh(() => { void loadLocal(true); }, localBusy);
onMounted(() => {
  void loadLocal(!!saved);
  if (saved?.top) requestAnimationFrame(() => {
    if (!signal.aborted) window.scrollTo({ top: saved.top, behavior: "instant" });
  });
});
if (!saved || next === props.page) void loadRemote();
onBeforeUnmount(() => {
  controller.abort();
  if (!["item-detail", "media-detail", "person", "remote-detail", "player"].includes(String(router.currentRoute.value.name))) return;
  lastSearch = { key, top: window.scrollY, local: local.value, offset, moreLocal: moreLocal.value, remote: remote.value, next };
});
</script>

<template>
  <div>
    <section v-show="local.length || moreLocal">
      <h2 v-if="localCards.length" class="mb-4 text-xl font-semibold">{{ $t('discovery.local') }}</h2>
      <div ref="localGrid" class="grid poster-grid">
        <MediaList :items="localCards" @changed="loadLocal(true)" />
      </div>
    </section>
    <div v-if="localFailed" role="alert" class="mt-6 flex items-center gap-4 text-sm text-muted">
      {{ $t('discovery.searchFailed') }}
      <button type="button" class="text-primary-300 hover:underline" @click="loadLocal()">{{ $t('common.retry') }}</button>
    </div>
    <div v-else-if="moreLocal && !localBusy" ref="localEnd" class="h-px" aria-hidden="true"></div>
    <LoadingSkeleton v-if="firstLocalPending || (empty && remoteBusy)" heading />
    <template v-else>
      <HorizontalRow v-if="people.length" :class="{ 'mt-9': localCards.length }" :display-name="$t('discovery.people')" :count="people.length">
        <RouterLink v-for="person in people" :key="person.id" :to="{ name: 'person', params: { id: person.id } }"
          class="group w-28 shrink-0 snap-start text-center sm:w-32">
          <div class="mx-auto grid aspect-2/3 w-24 place-items-center overflow-hidden rounded-sm bg-surface sm:w-28">
            <img v-if="person.portrait" :src="person.portrait" alt="" referrerpolicy="no-referrer" loading="lazy" class="size-full object-cover" />
            <svg v-else aria-hidden="true" class="w-3/5 text-white/25" viewBox="0 0 24 24" fill="currentColor">
              <circle cx="12" cy="8" r="5" /><path d="M2 22a10 8 0 0 1 20 0Z" />
            </svg>
          </div>
          <h3 class="mt-3 text-sm font-semibold group-hover:underline underline-offset-4">{{ person.name }}</h3>
        </RouterLink>
        <div v-if="canLoadRemote && !titles.length" ref="remoteEnd" class="w-px shrink-0" aria-hidden="true"></div>
      </HorizontalRow>
      <section v-if="titles.length" :class="{ 'mt-9': people.length || localCards.length }">
        <h2 v-if="remoteCards.length" class="mb-4 text-xl font-semibold">{{ $t('discovery.remote') }}</h2>
        <div ref="remoteGrid" class="grid poster-grid">
          <DiscoveryResults :results="remoteCards" />
        </div>
      </section>
      <div v-if="remoteFailed" role="alert" class="mt-8 flex items-center gap-4 text-sm text-muted">
        {{ $t('discovery.offline') }}
        <button type="button" class="text-primary-300 hover:underline" @click="loadRemote">{{ $t('common.retry') }}</button>
      </div>
      <div v-else-if="canLoadRemote && (!people.length || titles.length)" ref="remoteEnd" class="h-px" aria-hidden="true"></div>
      <p v-if="localBusy || remoteBusy" role="status" class="sr-only">{{ $t('common.loading') }}</p>
      <p v-else-if="empty && !localFailed && !remoteFailed && !remote.has_more" role="status" class="empty-state">{{ $t('discovery.noResults', {query}) }}</p>
    </template>
  </div>
</template>
