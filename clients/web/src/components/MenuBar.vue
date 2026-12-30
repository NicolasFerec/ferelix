<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import {useI18n} from "vue-i18n";
import { useRoute } from "vue-router";
import { auth, getAccessToken, type Library, libraries as libraryApi } from "@/api/client";
import DesktopNavigation from "@/components/DesktopNavigation.vue";
import InlineSearch from "@/components/InlineSearch.vue";
import { useDesktopCatalogue } from "@/composables/useDesktopCatalogue";
import { useUser } from "@/composables/useUser";
import { useWatchlistArrivals } from "@/composables/useWatchlistArrivals";
import {viewer} from "@/services/accounts";
import ActivityIndicator from "./ActivityIndicator.vue";
import AdminNotifications from "./AdminNotifications.vue";
import InboxPanel from "./InboxPanel.vue";
import MobileNavigation from "./MobileNavigation.vue";
import ModalDialog from "./ModalDialog.vue";
import Notices from "./Notices.vue";

const route = useRoute();
const desktop = useDesktopCatalogue();

const { user, isAdmin, clearUser, loadUser } = useUser();
const arrivals = useWatchlistArrivals(user);
const props = defineProps<{ menuLibraries?: Library[]; hideNotices?: boolean }>();
const fetchedLibraries = ref<Library[]>([]);
const libraries = computed(() => props.menuLibraries ?? fetchedLibraries.value);
const aboutOpen = ref(false);
const userMenu = ref<HTMLDetailsElement | null>(null);
const avatar = computed(() => {
  if (!user.value?.profile_image_url) return null;
  const url = new URL(user.value.profile_image_url, window.location.origin);
  const token = getAccessToken();
  if (token) url.searchParams.set("api_key", token);
  return `${url.pathname}${url.search}`;
});
const activeLibrary = computed(() => Number(route.name === "library" ? route.params.id : route.query.libraryId));
function closeMenus(event?: Event) {
  if (!event || event.type === "keydown") {
    if (event instanceof KeyboardEvent && event.key !== "Escape") return;
    if (userMenu.value?.open) { userMenu.value.open = false; userMenu.value.querySelector("summary")?.focus(); }
  } else if (userMenu.value && !userMenu.value.contains(event.target as Node)) userMenu.value.open = false;
}
const {t}=useI18n();
async function logout() {
  if(!confirm(t("accounts.confirm",{name:user.value?.username}))) return;
  try { await auth.logout(); } catch { alert(t("auth.unavailable")); return; }
  clearUser();
  location.replace("/");
}
onMounted(() => {
  void loadUser();
  if (!props.menuLibraries) void libraryApi.getLibraries().then(value => { fetchedLibraries.value = value; }).catch(() => {});
  document.addEventListener("click", closeMenus);
  document.addEventListener("keydown", closeMenus);
});
onUnmounted(() => { document.removeEventListener("click", closeMenus); document.removeEventListener("keydown", closeMenus); });
watch(() => route.fullPath, () => closeMenus());
</script>

<template>
  <header :class="desktop ? 'desktop-menu' : 'sticky top-0 z-50 border-b border-white/5 bg-background/95 backdrop-blur-md'">
    <div :class="desktop ? 'desktop-content' : 'mx-auto flex min-h-18 max-md:gap-x-1 max-md:py-3 flex-wrap md:flex-nowrap max-w-[1600px] items-center gap-y-2 px-3 md:gap-5 sm:px-8 lg:px-12'">
      <DesktopNavigation v-if="desktop" :libraries="libraries" :active-library="activeLibrary" :arrivals="arrivals" />
      <template v-else>
        <RouterLink to="/" class="mr-auto shrink-0 md:mr-0">
          <img v-if="isAdmin" src="/assets/brand/ferelix-icon.svg" alt="Ferelix" class="size-8 min-[360px]:hidden" />
          <img src="/assets/brand/ferelix-wordmark.svg" alt="Ferelix" width="110" height="35" class="block h-auto w-20 sm:w-27.5" :class="{ 'max-[360px]:hidden': isAdmin }" />
        </RouterLink>
        <nav class="ferelix-hide-scrollbar hidden min-w-0 items-center gap-1 overflow-x-auto md:flex" :aria-label="$t('common.menu')">
          <RouterLink to="/" class="shrink-0 rounded-lg px-3 py-2 text-sm transition-colors" :class="route.name === 'home' ? 'bg-white/8 text-white' : 'text-muted hover:text-white'">{{ $t('common.homepage') }}</RouterLink>
          <RouterLink to="/watchlist" class="shrink-0 rounded-lg px-3 py-2 text-sm transition-colors" :class="route.name === 'watchlist' ? 'bg-white/8 text-white' : 'text-muted hover:text-white'">{{ $t('watchlist.title') }}<span v-if="arrivals" role="status" class="ml-1.5 inline-flex min-w-5 justify-center rounded-sm bg-primary-600 px-1 text-xs font-semibold leading-5 text-white" :title="$t('watchlist.arrivals', arrivals)" :aria-label="$t('watchlist.arrivals', arrivals)">{{ arrivals }}</span></RouterLink>
          <RouterLink v-for="library in libraries" :key="library.id" :to="`/library/${library.id}`" class="max-w-48 shrink-0 truncate rounded-lg px-3 py-2 text-sm transition-colors" :class="activeLibrary === library.id ? 'bg-white/8 text-white' : 'text-muted hover:text-white'">{{ library.name }}</RouterLink>
        </nav>
      </template>
      <div :class="desktop ? 'desktop-tools' : 'contents md:flex md:min-w-0 md:items-center md:gap-3 md:grow md:shrink-0'">
        <InlineSearch v-if="!desktop" class="md:mr-auto md:shrink-0" :class="route.name === 'search' ? 'max-md:order-last max-md:basis-full max-md:pb-3 max-md:mt-1' : 'max-md:hidden'" />
        <AdminNotifications v-if="isAdmin" :key="user?.id" />
        <InboxPanel v-if="isAdmin" badge />
        <ActivityIndicator v-if="isAdmin" />
        <RouterLink v-if="isAdmin" to="/dashboard" :aria-label="$t('common.dashboard')" :title="$t('common.dashboard')"
          class="menu-tool grid size-9 shrink-0 place-items-center rounded-sm text-muted hover:text-white focus-visible:outline-2">
          <svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <path stroke-linejoin="round" d="M10 2h4l.5 2.5 2 1.15 2.4-.8 2 3.46-1.9 1.7v3.98l1.9 1.7-2 3.46-2.4-.8-2 1.15L14 22h-4l-.5-2.5-2-1.15-2.4.8-2-3.46 1.9-1.7v-3.98l-1.9-1.7 2-3.46 2.4.8 2-1.15Z" />
            <circle cx="12" cy="12" r="3.5" />
          </svg>
          <span class="sr-only">{{ $t('common.dashboard') }}</span>
        </RouterLink>
        <details ref="userMenu" class="relative">
          <summary class="flex cursor-pointer list-none items-center gap-3 text-sm font-semibold text-gray-200 [&::-webkit-details-marker]:hidden" :aria-label="$t('common.userMenu')">
            <span class="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-full border border-outline bg-surface hover:border-primary-400">
              <img v-if="avatar" :src="avatar" alt="" width="40" height="40" class="size-full object-cover" /><span v-else>{{ user?.username?.slice(0, 2).toUpperCase() || '…' }}</span>
            </span>
            <span v-if="desktop" class="truncate">{{ user?.username }}</span>
          </summary>
          <div class="absolute z-70 min-w-56 rounded-xl border border-outline bg-surface p-2 shadow-2xl"
            :class="desktop ? 'bottom-full left-0 mb-2 max-h-[calc(100dvh-5rem)] overflow-y-auto' : 'right-0 mt-3 overflow-hidden'">
            <p class="truncate border-b border-outline px-3 py-3 text-sm font-semibold">{{ user?.username }}</p>
            <RouterLink to="/profile" class="mt-1 block rounded-lg px-3 py-3 text-sm text-gray-200 hover:bg-white/5">{{ $t('reader.profile') }}</RouterLink>
            <RouterLink to="/accounts" class="block rounded-lg px-3 py-3 text-sm hover:bg-white/5">{{ $t("accounts.switch") }}</RouterLink>
            <RouterLink to="/devices" class="block rounded-lg px-3 py-3 text-sm hover:bg-white/5">{{ $t("accounts.devices") }}</RouterLink>
            <RouterLink v-if="!viewer()" to="/tv" class="block rounded-lg px-3 py-3 text-sm text-gray-200 hover:bg-white/5">{{ $t("accounts.pair") }}</RouterLink>
            <RouterLink to="/settings" class="mt-1 block rounded-lg px-3 py-3 text-sm text-gray-200 hover:bg-white/5">{{ $t('common.settings') }}</RouterLink>
            <button type="button" class="block w-full rounded-lg px-3 py-3 text-left text-sm text-gray-200 hover:bg-white/5" aria-haspopup="dialog" @click="closeMenus(); aboutOpen=true">{{ $t('settings.aboutFerelix') }}</button>
            <button type="button" class="block w-full rounded-lg px-3 py-3 text-left text-sm text-gray-200 hover:bg-white/5" @click="logout">{{ $t('common.logout') }}</button>
          </div>
        </details>
      </div>
    </div>
    <ModalDialog v-if="aboutOpen" width="sm" :label="$t('settings.aboutFerelix')" @close="aboutOpen=false">
      <div class="text-sm text-muted">
        <a href="https://www.themoviedb.org" target="_blank" rel="noopener noreferrer" aria-label="The Movie Database">
          <img src="/assets/brand/tmdb.svg" alt="TMDB" width="120" height="16" class="mb-3 h-auto w-30" />
        </a>
        <p>{{ $t('settings.tmdbAttribution') }}</p>
      </div>
    </ModalDialog>
  </header>
  <MobileNavigation v-if="!desktop" :arrivals="arrivals" />
  <Notices v-if="user && !hideNotices" :key="user.id" />
</template>

<style>
/* Reserve only the closed width, including on views with no outer wrapper. */
html:has(.desktop-menu) {
    --catalogue-header: 0rem;
}
:has(> .desktop-menu) {
    --rail: 4.5rem;
    padding-left: var(--rail);
}
.desktop-menu {
    --rail-expanded: 0;
    position: fixed;
    inset: 0 auto 0 0;
    z-index: 50;
    width: var(--rail);
    background: var(--color-surface);
    border-right: 1px solid var(--color-outline);
    --rail-transition: 210ms ease;
    transition: width var(--rail-transition);
}
.desktop-menu::before {
    content: "";
    position: absolute;
    inset: 0 auto 0 100%;
    width: 100vw;
    pointer-events: none;
    background: rgb(0 0 0 / 36%);
    opacity: var(--rail-expanded);
    transition: opacity var(--rail-transition);
}
.desktop-menu:is(:hover, :has(:focus-visible, details[open], input:focus)) {
    width: 16rem;
    --rail-expanded: 1;
}
.desktop-content {
    display: flex;
    flex-direction: column;
    height: 100%;
    padding: 1.25rem .75rem 1rem;
    font-size: .9375rem;
    font-weight: 500;
}
.desktop-tools {
    display: flex;
    flex-direction: column;
    flex-shrink: 0;
    border-top: 1px solid var(--color-outline);
    padding-top: .5rem;
}
.desktop-tools .menu-tool {
    position: relative;
    display: flex;
    justify-content: flex-start;
    width: 100%;
    height: 2.5rem;
    gap: 0;
    border-radius: var(--ui-radius);
}
.desktop-tools .menu-tool > svg {
    width: 1.25rem;
    margin-inline: .875rem;
    flex: none;
}
.desktop-tools .menu-tool::after {
    content: attr(aria-label);
    opacity: var(--rail-expanded);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: .875rem;
}
.desktop-tools .menu-tool > span.absolute {
    inset: 0 auto auto 1.75rem;
}
.desktop-tools .menu-tool > span.tabular-nums {
    position: absolute;
    top: 0;
    left: 1.9rem;
    font-size: .75rem;
}
.desktop-tools summary {
    overflow: hidden;
    padding: .25rem;
    margin-top: .5rem;
}
.desktop-tools summary > span:last-child {
    opacity: var(--rail-expanded);
}
@media (prefers-reduced-motion: no-preference) {
    .desktop-tools summary > span:last-child,
    .desktop-tools .menu-tool::after {
        transition: opacity 160ms ease;
    }
}
.desktop-tools summary:hover > span:first-child { border-color: var(--color-primary-400); }
@media (height < 35rem) {
    .desktop-content { padding-block: .5rem; }
    .desktop-tools .menu-tool { height: 2rem; }
}
@media (prefers-reduced-motion: reduce) {
    .desktop-menu { --rail-transition: 0s; }
}
</style>
