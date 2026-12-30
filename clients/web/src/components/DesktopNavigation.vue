<script setup lang="ts">
import { useRoute } from "vue-router";
import type { Library } from "@/api/client";
import AdminIcon from "./AdminIcon.vue";
import InlineSearch from "./InlineSearch.vue";

defineProps<{ libraries: Library[]; activeLibrary: number; arrivals: number }>();
const route = useRoute();
</script>

<template>
  <RouterLink to="/" class="brand block shrink-0 overflow-hidden rounded-md">
    <img src="/assets/brand/ferelix-wordmark.svg" alt="Ferelix" width="132" height="42" class="max-w-none" />
  </RouterLink>
  <InlineSearch class="rail-search" />
  <nav class="ferelix-hide-scrollbar min-h-0 flex-1 overflow-y-auto overflow-x-hidden" :aria-label="$t('common.menu')">
    <RouterLink to="/" :aria-current="route.name === 'home' ? 'page' : undefined">
      <AdminIcon name="home" /> <span>{{ $t('common.homepage') }}</span>
    </RouterLink>
    <RouterLink to="/watchlist" :aria-current="route.name === 'watchlist' ? 'page' : undefined" class="relative">
      <AdminIcon name="bookmark" /> <span>{{ $t('watchlist.title') }}</span>
      <span v-if="arrivals" role="status" class="absolute top-0 left-7 min-w-4 rounded-sm bg-primary-600 px-1 text-center text-[10px] leading-4 text-white"
        :title="$t('watchlist.arrivals', arrivals)" :aria-label="$t('watchlist.arrivals', arrivals)">{{ arrivals }}</span>
    </RouterLink>
    <hr v-if="libraries.length" class="my-3 border-outline" />
    <RouterLink v-for="library in libraries" :key="library.id" :to="`/library/${library.id}`"
      :aria-current="activeLibrary === library.id ? 'page' : undefined" :title="library.name">
      <AdminIcon :name="library.icon ?? (library.library_type === 'movie' ? 'movie' : 'tv_show')" />
      <span>{{ library.name }}</span>
    </RouterLink>
  </nav>
</template>

<style scoped>
.brand img {
    margin-left: .35rem;
    /* The top stroke of the F extends three units beyond the start of the e. */
    clip-path: polygon(0 0, 25% 0, 25% 34%, 23% 34%, 23% 100%, 0 100%);
    transition: clip-path 210ms ease;
}
:global(.desktop-menu:is(:hover, :has(:focus-visible, details[open], input:focus)) .brand img) {
    clip-path: polygon(0 0, 100% 0, 100% 34%, 100% 34%, 100% 100%, 0 100%);
}
nav a {
    display: flex;
    align-items: center;
    height: 2.75rem;
    margin-bottom: .25rem;
    border-radius: var(--ui-radius);
    white-space: nowrap;
    color: var(--color-muted);
    outline-offset: -2px;
}
nav svg {
    width: 1.375rem;
    margin-inline: .8125rem;
}
nav span:first-of-type {
    opacity: var(--rail-expanded);
    overflow: hidden;
    text-overflow: ellipsis;
    padding-right: .5rem;
}
nav a[aria-current] {
    background: color-mix(in srgb, var(--color-primary-400) 15%, transparent);
    color: var(--color-primary-200);
}
nav a:is(:hover, :focus-visible) {
    background: var(--color-primary-600);
    color: white;
}
.rail-search {
    width: 100%;
    margin-block: 1rem .25rem;
}
.rail-search :deep(input) {
    padding-left: 3rem;
    padding-right: .5rem;
    background: transparent;
    border-color: transparent;
}
.rail-search :deep(input:is(:focus, :hover)) {
    background: var(--color-background);
    border-color: var(--color-outline);
}
.rail-search :deep(button[type=submit]) {
    left: .25rem;
    right: auto;
}
.rail-search :deep(#inline-search-panel) {
    position: absolute;
    inset: 100% auto auto 0;
    width: 24rem;
    max-height: calc(100dvh - 9rem);
    margin-top: .5rem;
    z-index: 1;
}
@media (prefers-reduced-motion: no-preference) {
    nav span:first-of-type { transition: opacity 160ms ease; }
}
@media (prefers-reduced-motion: reduce) {
    .brand img { transition: none; }
}
</style>
