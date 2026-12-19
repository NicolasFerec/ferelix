<script setup lang="ts">
import { onUnmounted, ref, shallowRef, watch } from "vue";
import { community, type Notice } from "@/api/client";
import { communityRevision } from "@/composables/useActivity";
import { selected } from "@/services/accounts";
import { reminder } from "@/services/noticeReminder";

const props = defineProps<{ player?: boolean; inline?: boolean }>();
const notices = shallowRef<Notice[]>([]);
const alert = shallowRef<Notice>();
const now = ref(Date.now());
const error = ref(false);
const expanded = ref(false);
let request = 0;
let until = 0;
async function load() {
  const key = ++request;
  try {
    const data = await community.notices();
    if (key === request) {
      notices.value = data;
      tick();
    }
  } catch {
    if (key === request) notices.value = [];
  }
}
function tick() {
  now.value = Date.now();
  if (!props.player) return;
  if (now.value < until && notices.value.some((n) => n.id === alert.value?.id && n.revision === alert.value.revision))
    return;
  alert.value = undefined;
  const accountId = selected();
  if (!accountId) return;
  for (const n of notices.value) {
    const key = reminder(n, now.value, accountId);
    if (key && !localStorage.getItem(key)) {
      localStorage.setItem(key, "1");
      alert.value = n;
      until = now.value + 9000;
      break;
    }
  }
}
watch(communityRevision, load, { immediate: true });
const timer = setInterval(tick, 2000);
const reload = setInterval(load, 30000);
onUnmounted(() => {
  clearInterval(timer);
  clearInterval(reload);
  request++;
});
async function seen(n: Notice) {
  try {
    await community.seen(n.id, n.revision);
    await load();
    error.value = false;
  } catch {
    error.value = true;
  }
}
</script>
<template>
  <div
    v-if="(!player && notices.length) || (player && alert)"
    :class="player ? 'pointer-events-none absolute inset-x-5 top-20 z-50 mx-auto max-w-xl' : inline ? 'mb-6 flow-root' : 'mx-auto max-w-7xl px-4'"
  >
    <button
      type="button"
      v-if="!player && notices.some((n) => n.seen)"
      class="my-1 text-xs text-muted"
      @click="expanded = !expanded"
    >
      {{ $t("community.announcements") }} · {{ notices.length }} ▾
    </button>
    <article
      v-for="n in player
        ? alert
          ? [alert]
          : []
        : notices.filter((n) => (!n.seen || expanded) && (!n.expires || n.expires > now))"
      :key="n.id"
      role="status"
      class="my-2 flex items-center justify-between gap-3 rounded-lg border bg-surface p-3 text-sm shadow-lg"
      :class="
        n.kind === 'urgent' ? 'border-red-400' : n.kind === 'maintenance' ? 'border-amber-400' : 'border-primary-400'
      "
    >
      <div class="min-w-0 break-words">
        <strong>{{ $t("community." + n.kind) }} · {{ n.title }}</strong>
        <p v-if="n.maintenance">
          {{ new Date(n.maintenance).toLocaleString() }}
          <span v-if="n.maintenance > now"
            >· {{ Math.ceil((n.maintenance - now) / 60000) }} {{ $t("community.minutes") }}</span
          >
        </p>
        <p class="whitespace-pre-wrap" :class="player ? 'line-clamp-3' : ''">{{ n.message }}</p>
      </div>
      <button type="button" v-if="!player && !n.seen" class="button-secondary shrink-0" @click="seen(n)">
        {{ $t(n.receipt ? "community.ack" : "common.close") }}
      </button>
    </article>
    <p v-if="error" class="form-error">{{ $t("community.failedRequest") }}</p>
  </div>
</template>
