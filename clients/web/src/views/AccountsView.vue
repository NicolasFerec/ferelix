<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { checkAccount, removeAccount } from "@/api/client";
import AccountOptions from "@/components/AccountOptions.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import { account, accounts, type Grant, MAX_ACCOUNTS, moveAccount, observeAccounts, selectAccount, selected } from "@/services/accounts";
import { safeReturnTo } from "@/services/authNavigation";
import {changeDesktopServer, desktop} from "@/services/desktop";

const { t } = useI18n();
const route = useRoute();
const list = shallowRef(accounts());
const busy = ref(false);
const error = ref("");
const colors = [
  "from-[#e6aa49] to-[#9b580b]",
  "from-[#538cff] to-[#143c99]",
  "from-[#b184ef] to-[#59359a]",
  "from-[#31b9ac] to-[#11605b]",
  "from-[#ee9279] to-[#a43e5a]",
];

const target = ref("");
const menu = computed(() => list.value.find(entry => entry.session_id === target.value));
const action = ref<"menu" | "move" | "remove">("menu");
const moving = computed(() => action.value === "move" && !!menu.value);
const position = ref(0);
const preview = computed(() => {
  if (!moving.value || !menu.value) return list.value;
  const items = list.value.filter(entry => entry !== menu.value);
  items.splice(position.value, 0, menu.value);
  return items;
});
async function focusProfile() {
  await nextTick();
  document.querySelector<HTMLButtonElement>("[data-selected-profile]")?.focus();
}
function startMoving() {
  position.value = list.value.findIndex(entry => entry.session_id === target.value);
  action.value = "move";
  focusProfile();
}
function shift(delta: number) {
  position.value = Math.max(0, Math.min(list.value.length - 1, position.value + delta));
  focusProfile();
}
function handleKey(event: KeyboardEvent) {
  if (!moving.value) return;
  if (event.key === "ArrowLeft") shift(-1);
  else if (event.key === "ArrowRight") shift(1);
  else if (event.key === "Escape") close();
  else if (event.key === "Enter" && (event.target as HTMLElement)?.hasAttribute("data-selected-profile")) {
    if (!event.repeat) confirmMove();
  } else return;
  event.preventDefault();
}
// A touch release can dispatch a click on the newly opened dialog backdrop.
let held = false;
function suppressRelease(event: MouseEvent) {
  if (held && event.detail > 0) {
    event.preventDefault();
    event.stopPropagation();
  }
  held = false;
}
let hold: ReturnType<typeof setTimeout> | undefined;
function cancelHold() {
  clearTimeout(hold);
}
onUnmounted(cancelHold);
function showActions(entry: Grant) {
  cancelHold();
  if (busy.value || moving.value) return;
  error.value = "";
  target.value = entry.session_id;
  action.value = "menu";
}
function startHold(entry: Grant, event: PointerEvent) {
  cancelHold();
  if (event.button !== 0 || !event.isPrimary) return;
  if (moving.value) return;
  hold = setTimeout(() => {
    held = true;
    showActions(entry);
  }, 550);
}
function close() {
  action.value = "menu";
  target.value = "";
  error.value = "";
}
function confirmMove() {
  moveAccount(target.value, position.value);
  close();
  reload();
}
async function remove() {
  if (!menu.value || busy.value) return;
  const id = String(menu.value.user.id);
  const current = selected() === id;
  busy.value = true;
  try {
    await removeAccount(id);
    close();
    if (current) location.replace(accounts().length ? "/accounts" : "/login");
    else reload();
  } catch {
    error.value = t("auth.unavailable");
  } finally {
    busy.value = false;
  }
}

function reload() {
  list.value = accounts();
  if (target.value && (!menu.value || (moving.value && list.value.length < 2))) close();
  if (moving.value) position.value = Math.min(position.value, list.value.length - 1);
  if (!list.value.length) location.replace("/login");
}
onUnmounted(observeAccounts(reload));
onMounted(async () => {
  await Promise.allSettled(list.value.map(entry => checkAccount(String(entry.user.id))));
  reload();
});

async function choose(entry: Grant) {
  if (busy.value || menu.value) return;
  const id = String(entry.user.id);
  busy.value = true;
  try {
    await checkAccount(id);
    if (!account(id)) return reload();
    selectAccount(id);
    location.replace(safeReturnTo(route.query.redirect));
  } catch {
    error.value = t("auth.unavailable");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <main id="main-content" @keydown="handleKey" @pointerdown.capture="held = false" @click.capture="suppressRelease" class="flex min-h-dvh flex-col items-center bg-linear-to-b from-[#101b31] via-background to-background px-5 py-9 text-center sm:py-14">
    <img src="/assets/brand/ferelix-wordmark.svg" alt="Ferelix" width="144" />
    <section class="flex flex-1 flex-col items-center justify-center gap-10 py-14 sm:gap-14">
      <h1 class="text-3xl font-semibold tracking-tight sm:text-5xl">{{ $t(moving ? 'accounts.moveHint' : 'accounts.who') }}</h1>
      <TransitionGroup tag="div" move-class="motion-safe:transition-transform motion-safe:duration-200" class="flex max-w-5xl flex-wrap justify-center gap-5 sm:gap-7 lg:gap-12">
        <div v-for="entry in preview" :key="entry.session_id" class="relative w-28 sm:w-40" :class="{ 'z-10': moving && entry === menu, 'max-sm:w-[min(24vw,6.5rem)] sm:max-lg:w-[14vw]': list.length >= MAX_ACCOUNTS }">
        <button type="button" class="group w-full cursor-pointer select-none outline-none" :data-selected-profile="entry === menu || undefined"
          :disabled="busy || (moving && entry !== menu)" :aria-haspopup="moving ? undefined : 'dialog'" :title="moving ? undefined : $t('accounts.actionsHint')"
          @pointerdown="startHold(entry, $event)" @pointerleave="cancelHold" @pointercancel="cancelHold" @pointerup="cancelHold"
          @contextmenu.prevent="showActions(entry)" @keydown.shift.f10.prevent="showActions(entry)" @keydown.context-menu.prevent="showActions(entry)"
          @click="moving ? confirmMove() : choose(entry)">
          <span class="grid aspect-square place-items-center overflow-hidden rounded-full bg-linear-to-br text-5xl font-medium text-white transition ring-offset-4 ring-offset-background sm:text-6xl"  :class="[colors[entry.user.id % colors.length], moving ? (entry === menu ? 'ring-4 ring-primary-300' : 'opacity-45') : 'group-hover:ring-4 group-focus-visible:ring-4 ring-white']">
            <img draggable="false" v-if="entry.user.profile_image_url" class="size-full object-cover" alt="" :src="`/api/v1/users/${entry.user.id}/profile-image?api_key=${encodeURIComponent(entry.access_token)}`" />
            <span v-else>{{ entry.user.username.slice(0,1).toUpperCase() }}</span>
          </span>
          <span class="mt-5 block truncate text-lg text-gray-300 group-hover:text-white group-focus-visible:text-white sm:text-xl">{{ entry.user.username }}</span>
        </button>
        <div v-if="moving && entry === menu" class="pointer-events-none absolute inset-x-0 top-0 aspect-square">
          <button v-for="delta in [-1, 1]" :key="delta" type="button"
            class="pointer-events-auto absolute top-1/2 grid size-9 -translate-y-1/2 cursor-pointer place-items-center bg-transparent text-white disabled:cursor-default disabled:text-white/30"
            :class="delta < 0 ? '-left-6 lg:-left-10' : '-right-6 lg:-right-10'"
            :aria-label="$t(delta < 0 ? 'accounts.left' : 'accounts.right')"
            :disabled="position + delta < 0 || position + delta >= list.length" @click="shift(delta)">
            <svg viewBox="0 0 24 24" class="size-6" :class="{ 'rotate-180': delta < 0 }" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>
          </button>
        </div>
        </div>
      </TransitionGroup>
      <p v-if="error && !menu" role="alert">{{ error }}</p>
    </section>
    <footer v-if="moving" class="flex items-center gap-8">
      <button type="button" class="text-gray-300" @click="close">{{ $t('common.cancel') }}</button>
      <button type="button" class="font-semibold text-primary-300" @click="confirmMove">{{ $t('accounts.ok') }}</button>
    </footer>
    <footer v-else class="flex flex-wrap items-center justify-center gap-x-3 gap-y-3 text-[13px] sm:gap-x-8 sm:text-base">
      <template v-if="list.length < MAX_ACCOUNTS">
        <RouterLink :to="{ name: 'login', query: { redirect: route.query.redirect } }" class="py-2 text-primary-300 underline-offset-4 hover:underline focus-visible:underline">{{ $t('accounts.add') }}</RouterLink>
        <span aria-hidden="true" class="hidden h-5 w-px bg-white/20 min-[380px]:block"></span>
      </template>
    <button v-if="desktop" type="button" class="button-secondary mt-4" @click="changeDesktopServer(t('desktop.confirm'))">{{t('desktop.change')}}</button>
      <AccountOptions compact />
    </footer>
    <ModalDialog v-if="menu && !moving" :label="menu.user.username" width="sm" :busy="busy" @close="close">
      <div v-if="action === 'menu'" class="grid gap-2">
        <button v-if="list.length > 1" type="button" class="button-secondary" @click="startMoving">{{ $t('accounts.reorder') }}</button>
        <button type="button" class="button-secondary text-red-300" @click="action = 'remove'">{{ $t('accounts.removeLocal') }}</button>
      </div>
      <div v-else>
        <p>{{ $t('accounts.confirmLocal') }}</p>
        <p v-if="error" class="form-error" role="alert">{{ error }}</p>
        <div class="mt-5 flex justify-end gap-3">
          <button type="button" class="button-secondary" :disabled="busy" @click="close">{{ $t('common.cancel') }}</button>
          <button type="button" class="button-primary" :disabled="busy" @click="remove">{{ $t('accounts.remove') }}</button>
        </div>
      </div>
    </ModalDialog>
  </main>
</template>
