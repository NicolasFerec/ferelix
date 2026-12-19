<script setup lang="ts">
import { ref, shallowRef, watch } from "vue";
import { community, type PublicIssue, reportTargets } from "@/api/client";
import { communityRevision } from "@/composables/useActivity";
import IssueDialog from "./IssueDialog.vue";

const props = defineProps<{
  itemId?: number;
  fileId?: number | null;
  title?: string;
  container?: boolean;
  mine?: boolean;
}>();
const emit = defineEmits<{ reported: [number[]] }>();
const issues = shallowRef<PublicIssue[]>([]);
const target = ref<number>();
const current = shallowRef<PublicIssue>();
const selecting = ref(false);
const targets = shallowRef<Awaited<ReturnType<typeof reportTargets>>>([]);
const offset = ref(0);
watch([selecting, offset], async (_, __, cleanup) => {
  if (!selecting.value || !props.itemId) return;
  let stale = false;
  cleanup(() => {
    stale = true;
  });
  targets.value = [];
  try {
    const data = await reportTargets(props.itemId, offset.value);
    if (!stale) targets.value = data;
  } catch {
    if (!stale) message.value = "failedRequest";
  }
});
const revision = ref(0);
const message = ref("");
watch(
  [() => props.itemId, communityRevision, revision],
  async (_, __, cleanup) => {
    let stale = false;
    cleanup(() => {
      stale = true;
    });
    try {
      const result = props.mine
        ? await community.mine()
        : props.itemId
          ? (await community.page(props.itemId)).issues
          : [];
      if (!stale) {
        issues.value = result;
        emit(
          "reported",
          result.flatMap((i) => (i.item_id ? [i.item_id] : [])),
        );
      }
    } catch {
      if (!stale) issues.value = [];
    }
  },
  { immediate: true },
);
function choose(id?: number | null, issue?: PublicIssue) {
  current.value = issue;
  target.value = id ?? undefined;
  selecting.value = false;
  message.value = "";
}
function saved() {
  revision.value++;
  message.value = "sent";
}
async function fixed(i: PublicIssue) {
  try {
    await community.respond(i.id, {
      generation: i.generation,
      file_id: i.file_id,
      corrected: true,
      error: "",
      device: "",
      comment: "",
    });
    saved();
  } catch (e) {
    message.value = e instanceof Error && e.message === "429" ? "cooldown" : "failedRequest";
  }
}
</script>
<template>
  <div class="my-3 max-w-3xl text-sm">
    <details
      v-if="issues.length || mine"
      :open="issues.length === 1 && !mine"
      class="mb-2 rounded-lg border p-3"
      :class="
        mine || issues.every((i) => i.status === 'obsolete')
          ? 'border-outline bg-white/5'
          : 'border-amber-300/30 bg-amber-400/10'
      "
    >
      <summary class="cursor-pointer font-semibold">
        {{ mine ? "" : "⚠ " }}{{ $t(mine ? "community.mine" : "community.known") }} · {{ issues.length }}
      </summary>
      <article v-for="i in issues" :key="i.id" class="mt-3 space-y-2 border-t border-white/10 pt-3">
        <RouterLink v-if="i.item_id !== itemId" class="font-semibold text-primary-300" :to="'/items/' + i.item_id">{{
          i.title
        }}</RouterLink>
        <p>
          <strong>{{ $t("community." + i.category) }} · {{ $t("community." + i.reason) }}</strong> {{ i.label }} ·
          {{ $t("community." + i.status) }} <span v-if="i.file_id"> · #{{ i.file_id }}</span>
        </p>
        <p v-if="i.expires" class="text-muted">
          {{ $t("community.replaced") }} {{ new Date(i.expires).toLocaleString() }}
        </p>
        <p v-else class="text-muted">
          {{ $t("community.people") }} · {{ i.count }} · {{ new Date(i.updated ?? 0).toLocaleString() }}
        </p>
        <p v-for="(text, n) in i.comments" :key="n" class="whitespace-pre-wrap break-words">{{ text }}</p>
        <p v-if="i.reply" class="border-l-2 border-primary-400 pl-3 break-words">
          {{ $t("community.reply") }} · {{ i.reply }}
        </p>
        <div v-if="['open', 'working', 'obsolete'].includes(i.status)" class="flex flex-wrap gap-2">
          <RouterLink
            v-if="i.position != null && i.file_id"
            class="button-secondary"
            :to="{ name: 'player', params: { id: i.file_id }, query: { item: i.item_id, position: i.position } }"
            >▶ {{ Math.floor(i.position / 60) }}:{{ String(Math.floor(i.position % 60)).padStart(2, "0") }}</RouterLink
          >
          <button type="button" class="button-secondary" @click="choose(i.item_id, i)">
            {{ $t(i.expires ? "community.persists" : "community.confirm") }}
          </button>
          <button type="button" v-if="i.expires" class="button-secondary" @click="fixed(i)">
            {{ $t("community.fixed") }}
          </button>
        </div>
      </article>
    </details>
    <button
      type="button"
      v-if="!mine && (fileId || container)"
      class="text-muted hover:text-white"
      @click="container ? (selecting = !selecting) : choose(itemId)"
    >
      ⚑ {{ $t("community.report") }}
    </button>
    <p v-if="message" role="status">{{ $t("community." + message) }}</p>
    <select v-if="selecting" class="field-input" @change="choose(Number(($event.target as HTMLSelectElement).value))">
      <option value="" disabled selected>{{ $t("community.select") }}</option>
      <option v-for="e in targets.slice(0, 50)" :value="e.id" :key="e.id">{{ e.title }}</option>
    </select>
    <div v-if="selecting" class="flex gap-4">
      <button type="button" v-if="offset" @click="offset -= 50">{{ $t("common.previous") }}</button><button
        type="button"
        v-if="targets.length > 50"
        @click="offset += 50"
      >
        {{ $t("common.next") }}
      </button>
    </div>
    <IssueDialog
      v-if="target"
      :key="target"
      :item-id="target"
      :file-id="current?.file_id ?? (container ? undefined : fileId)"
      :issue="current"
      :title="current?.title ?? targets.find((e) => e.id === target)?.title ?? title"
      @close="target = undefined"
      @saved="saved"
    />
  </div>
</template>
