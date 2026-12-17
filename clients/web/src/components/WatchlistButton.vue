<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { notifyWatchlistChange } from "@/composables/useWatchlistArrivals";
import { watchlist, type FollowTarget } from "@/api/client";

const props = defineProps<{mediaId?:number | null; target?:FollowTarget; language?:string; inWatchlist:boolean; menu?:boolean}>();
const emit = defineEmits<{updated:[value:boolean]}>();
const { t } = useI18n();
const label = computed(() => t(props.inWatchlist ? "watchlist.remove" : "watchlist.add"));
const pending = ref(false);
const error = ref("");
async function toggle() {
  if (pending.value) return;
  pending.value = true;
  error.value = "";
  try {
    if (props.target) {
      const {kind, tmdb_id} = props.target;
      const saved = await watchlist.follow({kind, tmdb_id}, props.language ?? "en", !props.inWatchlist);
      emit("updated", saved);
      notifyWatchlistChange();
      return;
    }
    if (!props.mediaId) return;
    const result = props.inWatchlist ? await watchlist.remove(props.mediaId) : await watchlist.add(props.mediaId);
    emit("updated", result.in_watchlist);
  } catch { error.value = t("watchlist.updateFailed"); }
  finally { pending.value = false; }
}
</script>

<template>
  <div>
    <button type="button" :disabled="pending" :aria-pressed="inWatchlist" :aria-busy="pending" :title="label" :aria-label="label" :class="menu ? 'block w-full rounded-sm px-3 py-2.5 text-left text-sm hover:bg-white/5 focus-visible:bg-white/5 disabled:opacity-50' : 'button-icon'" @click="toggle">
      <template v-if="menu">{{ label }}</template>
      <svg v-else aria-hidden="true" class="size-5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
        <path d="M5 12h14" />
        <path v-if="!inWatchlist" d="M12 5v14" />
      </svg>
    </button>
    <p v-if="error" role="alert" class="mt-3 max-w-sm text-sm text-red-200">{{ error }}</p>
  </div>
</template>
