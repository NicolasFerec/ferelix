<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { type ItemCard, items as itemApi } from "@/api/client";
import PosterImage from "@/components/PosterImage.vue";

const route = useRoute();
const router = useRouter();
const root = ref<HTMLElement | null>(null);
const input = ref<HTMLInputElement | null>(null);

const fullSearch = computed(() => route.name === "search");
const focused = ref(false);
const expanded = computed(() => focused.value && !fullSearch.value);
const query = ref(typeof route.query.q === "string" ? route.query.q.slice(0, 200) : "");
const items = ref<ItemCard[]>([]);
const suggestions = computed(() => items.value.map(item => ({
  id: item.id, kind: item.kind, title: item.title, year: item.year, poster: itemApi.artworkUrl(item.poster_url),
})));
const loading = ref(false);
const failed = ref(false);
const retry = ref(0);
const term = computed(() => query.value.trim().slice(0, 200));
const resultsLocation = computed(() => ({ name: "search", query: term.value ? { q: term.value } : {} }));
function close(restoreFocus = false) {
  if (restoreFocus) input.value?.focus({ preventScroll: true });
  focused.value = false;
}
function outside(event: PointerEvent) {
  if (!root.value?.contains(event.target as Node)) close();
}
function focusOut(event: FocusEvent) {
  if (event.relatedTarget && !root.value?.contains(event.relatedTarget as Node)) close();
}
function moveResult(event: KeyboardEvent, direction: number) {
  const links = [...(root.value?.querySelectorAll<HTMLAnchorElement>("[data-search-result], [data-search-all]") || [])];
  if (!links.length) return;
  event.preventDefault();
  const index = links.indexOf(document.activeElement as HTMLAnchorElement);
  const next = index + direction;
  if (next < 0) input.value?.focus();
  else links[Math.min(next, links.length - 1)]?.focus();
}
async function showAll() {
  close();
  if (fullSearch.value) await router.replace(resultsLocation.value);
  else await router.push(resultsLocation.value);
}
watch([term, fullSearch, () => route.query.q], ([value, full, current], _, cleanup) => {
  if (!full || value === (current ?? "")) return;
  const timer = setTimeout(() => { void router.replace(resultsLocation.value); }, 300);
  cleanup(() => clearTimeout(timer));
});
watch([term, expanded, retry], ([value, open], _old, onCleanup) => {
  const controller = new AbortController();
  items.value = [];
  failed.value = false;
  loading.value = !!value && open;
  const timer = value && open ? setTimeout(async () => {
    try {
      const result = await itemApi.list({ q: value, skip: 0, limit: 5, available_titles: true }, controller.signal);
      if (!controller.signal.aborted) items.value = result;
    } catch {
      if (!controller.signal.aborted) failed.value = true;
    } finally {
      if (!controller.signal.aborted) loading.value = false;
    }
  }, 250) : undefined;
  onCleanup(() => { clearTimeout(timer); controller.abort(); });
});
watch(() => route.fullPath, () => {
  close();
  const current = typeof route.query.q === "string" ? route.query.q.slice(0, 200) : "";
  if (current !== term.value) query.value = current;
});
onMounted(() => {
  document.addEventListener("pointerdown", outside);
  if (fullSearch.value && !term.value) input.value?.focus({ preventScroll: true });
});
onUnmounted(() => document.removeEventListener("pointerdown", outside));
</script>

<template>
  <search ref="root" :aria-label="$t('discovery.title')" class="@container relative min-w-0 w-52 lg:w-64"
    @focusout="focusOut" @keydown.esc.stop.prevent="close(true)" @keydown.down="moveResult($event, 1)" @keydown.up="moveResult($event, -1)">
    <form class="relative" @submit.prevent="showAll">
      <label for="inline-search-input" class="sr-only">{{ $t(fullSearch ? 'discovery.fullPlaceholder' : 'discovery.searchLabel') }}</label>
      <input id="inline-search-input" ref="input" v-model="query" type="search" maxlength="200" autocomplete="off"
        class="h-10 w-full rounded-lg border border-outline bg-surface pl-3 pr-10 text-base md:text-sm text-white placeholder:text-muted @max-[150px]:pl-2 @max-[150px]:pr-8 @max-[150px]:placeholder:text-xs @max-[120px]:placeholder:text-transparent focus:border-primary-400 focus:outline-none"
        :placeholder="$t('discovery.title')" :aria-expanded="fullSearch ? undefined : expanded && !!term" :aria-controls="fullSearch ? undefined : 'inline-search-panel'"
        @focus="focused=true" @click="focused=true" @input="focused=true" />
      <button type="submit" class="absolute inset-y-0 right-0 flex size-10 items-center justify-center rounded-lg text-muted hover:text-white"
        :aria-label="$t('discovery.title')" :title="$t('discovery.title')">
        <svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg>
      </button>
    </form>
    <section v-if="expanded && term" id="inline-search-panel" :aria-label="$t('discovery.title')" class="fixed inset-x-3 top-20 max-h-[calc(100dvh-6rem)] overflow-y-auto rounded-lg border border-white/10 bg-surface p-3 shadow-2xl lg:absolute lg:inset-x-auto lg:right-0 lg:top-full lg:mt-3 lg:w-96">
      <div v-if="loading" role="status" :aria-label="$t('common.loading')" class="motion-safe:animate-pulse">
        <div aria-hidden="true" class="px-2 pb-2 pt-4"><div class="h-4 w-36 rounded-sm bg-white/10" /></div>
        <div v-for="i in 5" :key="i" class="flex items-center gap-3 p-2" aria-hidden="true">
          <div class="h-15 w-10 rounded-sm bg-white/10" />
          <div class="w-1/2 space-y-2">
            <div class="h-4 rounded-sm bg-white/10" />
            <div class="h-3 w-1/3 rounded-sm bg-white/5" />
          </div>
        </div>
      </div>
      <div v-else-if="failed" role="alert" class="px-2 py-5 text-sm"><p class="text-muted">{{ $t('discovery.searchFailed') }}</p><button class="mt-2 text-primary-300" type="button" @click="retry++">{{ $t('common.retry') }}</button></div>
      <template v-else-if="items.length">
        <h2 class="px-2 pb-2 pt-4 text-xs font-medium text-muted">{{ $t('discovery.bestMatches') }}</h2>
        <ul>
          <li v-for="item in suggestions" :key="item.id">
            <RouterLink data-search-result @click="close()" :to="{name:'item-detail', params:{id:item.id}, state:{previewId:item.id, previewKind:item.kind}, query:{returnTo:router.resolve(resultsLocation).fullPath}}" class="flex items-center gap-3 rounded-sm p-2 hover:bg-white/5 focus-visible:bg-white/5">
              <span class="w-10 shrink-0 overflow-hidden rounded-sm" :class="item.kind === 'episode' ? 'aspect-video' : 'h-15'">
                <PosterImage :src="item.poster" />
              </span>
              <span class="min-w-0"><span class="block truncate text-sm font-medium text-white">{{ item.title }}</span><span class="text-xs text-muted">{{ item.year }}</span></span>
            </RouterLink>
          </li>
        </ul>
      </template>
      <p v-else role="status" class="px-2 py-5 text-sm text-muted">{{ $t('discovery.empty', {query:term}) }}</p>
      <RouterLink v-if="term" data-search-all :to="resultsLocation" class="mt-2 flex items-center justify-between gap-2 hover:text-white border-t border-white/10 px-2 pb-1 pt-3 text-sm font-medium text-primary-300" @click="close()">{{ $t('discovery.viewAll') }}
        <svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h16m-7-7 7 7-7 7" /></svg>
      </RouterLink>
    </section>
  </search>
</template>
