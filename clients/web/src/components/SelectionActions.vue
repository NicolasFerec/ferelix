<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { items, metadata } from "@/api/client";
import { beginMetadataRefresh } from "@/composables/useActivity";
import { useUser } from "@/composables/useUser";
import ModalDialog from "./ModalDialog.vue";

const props = defineProps<{ ids: number[]; loadedOnly?: boolean; allSelected: boolean; hasWatched: boolean; hasUnwatched: boolean }>();
const emit = defineEmits<{ clear: []; all: []; changed: []; skipped: [ids: number[]] }>();
const busy = defineModel<boolean>("busy", { required: true });
const { isAdmin } = useUser();
const error = ref("");
const tooMany = computed(() => props.ids.length > 100);
const preview = ref<{ ids: number[]; watched: boolean; count: number; token: string }>();
watch(() => props.ids.join(","), () => { error.value = ""; preview.value = undefined; });

async function watchState(watched: boolean, confirmed = false) {
  if (busy.value || tooMany.value) return;
  const snapshot = confirmed ? preview.value : undefined;
  if (confirmed && !snapshot) return;
  const ids = snapshot?.ids ?? [...props.ids];
  busy.value = true;
  error.value = "";
  try {
    const result = await items.watchSelection(ids, watched, snapshot?.token);
    if (result.applied) {
      emit("clear");
      emit("changed");
    } else {
      preview.value = { ids, watched, count: result.count, token: result.revision_token };
    }
  } catch (cause) {
    preview.value = undefined;
    error.value = (cause as { status?: number })?.status === 409 ? "selection.conflict" : "selection.failed";
  } finally {
    busy.value = false;
  }
}

async function refresh() {
  if (busy.value || tooMany.value || !isAdmin.value) return;
  busy.value = true;
  error.value = "";
  const ids = [...props.ids];
  const finish = ids.map(id => ({ id, done: beginMetadataRefresh(id) }));
  let queued = new Set<number>();
  try {
    const { skipped } = await metadata.refreshSelection(ids);
    queued = new Set(ids.filter(id => !skipped.includes(id)));
    if (skipped.length) {
      emit("skipped", skipped);
      await nextTick();
      error.value = "selection.skipped";
    } else emit("clear");
  } catch {
    error.value = "selection.failed";
  } finally {
    for (const { id, done } of finish) done(queued.has(id));
    busy.value = false;
  }
}
</script>

<template>
  <Teleport to="body">
    <section :aria-label="$t('selection.actions')"
      class="fixed inset-x-3 bottom-[calc(var(--mobile-nav-height)+1.25rem)] z-50 mx-auto w-fit max-w-[calc(100%-1.5rem)] rounded-xl border border-outline bg-surface p-2 text-sm text-foreground shadow-2xl">
      <div class="flex flex-wrap items-center justify-center gap-2">
        <strong class="px-2" role="status">{{ $t('selection.count', { count: ids.length }) }}</strong>
        <button type="button" class="button-secondary" :disabled="busy || allSelected" @click="emit('all')">{{ $t(loadedOnly ? 'selection.loaded' : 'selection.all') }}</button>
        <button v-if="hasUnwatched" type="button" class="button-secondary" :disabled="busy || tooMany" @click="watchState(true)">{{ $t('items.markWatched') }}</button>
        <button v-if="hasWatched" type="button" class="button-secondary" :disabled="busy || tooMany" @click="watchState(false)">{{ $t('items.markUnwatched') }}</button>
        <button v-if="isAdmin" type="button" class="button-secondary" :disabled="busy || tooMany" @click="refresh">{{ $t('metadata.refresh') }}</button>
        <button type="button" class="button-icon" :aria-label="$t('selection.clear')" :title="$t('selection.clear')" :disabled="busy" @click="emit('clear')">
          <svg class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M6 6l12 12M6 18 18 6"/></svg>
        </button>
      </div>
      <p v-if="busy && !preview" role="status" class="p-2 text-center">{{ $t('common.loading') }}</p>
      <p v-if="tooMany" role="alert" class="p-2 text-center">{{ $t('selection.limit', { count: 100 }) }}</p>
      <p v-else-if="error" role="alert" class="p-2 text-center text-red-200">{{ $t(error) }}</p>
    </section>
  </Teleport>
  <ModalDialog v-if="preview" :label="$t('items.bulkTitle')" width="sm" :busy="busy" @close="preview=undefined">
    <p>{{ $t(preview.watched ? 'items.bulkWatched' : 'items.bulkUnwatched', { count: preview.count }) }}</p>
    <template #footer>
      <button type="button" class="button-secondary" :disabled="busy" @click="preview=undefined">{{ $t('common.cancel') }}</button>
      <button type="button" class="button-primary" :disabled="busy || !preview.count" @click="watchState(preview.watched,true)">{{ $t('items.confirm') }}</button>
    </template>
  </ModalDialog>
</template>
