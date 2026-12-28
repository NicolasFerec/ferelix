<script setup lang="ts">
import { computed, ref, shallowRef, watch } from "vue";
import { useRoute } from "vue-router";
import { community, type InboxQuery, type IssueEdit, libraries } from "@/api/client";
import { communityRevision } from "@/composables/useActivity";
import AdminIcon from "./AdminIcon.vue";
import ModalDialog from "./ModalDialog.vue";

const props = defineProps<{ badge?: boolean; compact?: boolean }>();
const full = !props.badge && !props.compact;
const inbox = shallowRef<Awaited<ReturnType<typeof community.inbox>>>();
const users = shallowRef<Awaited<ReturnType<typeof community.accounts>>>([]);
const libs = shallowRef<Awaited<ReturnType<typeof libraries.getLibraries>>>([]);
const query = ref<InboxQuery>({
  limit: full ? 30 : 4,
  sort: "recent",
  status: "",
  category: "",
  priority: "",
  library: 0,
  assignee: 0,
});
const skip = ref(0);
const selected = ref<number[]>([]);
const busy = ref(false);
const error = ref(false);
const preview = ref(false);
const refresh = ref(0);
const admins = computed(() => users.value.filter((u) => u.admin));
const statuses = ["open", "working", "obsolete"];
type Detail = Awaited<ReturnType<typeof community.detail>>;
const detail = shallowRef<Detail>();
const edit = ref<IssueEdit>({});
if (full)
  void Promise.all([community.accounts(), libraries.getLibraries()])
    .then(([u, l]) => {
      users.value = u;
      libs.value = l;
    })
    .catch(() => (error.value = true));
watch(
  query,
  () => {
    skip.value = 0;
    selected.value = [];
  },
  { deep: true },
);
watch(
  [query, skip, communityRevision, refresh],
  (_, __, cleanup) => {
    let stale = false;
    const timer = setTimeout(async () => {
      try {
        const data = await community.inbox({ ...query.value, skip: skip.value });
        if (!stale) inbox.value = data;
      } catch {
        if (!stale) error.value = true;
      }
    }, 150);
    cleanup(() => {
      stale = true;
      clearTimeout(timer);
    });
  },
  { deep: true, immediate: true },
);
async function open(id: number) {
  try {
    const d = await community.detail(id);
    detail.value = d;
    preview.value = false;
    edit.value = { priority: d.priority, private: d.private, reply: d.reply, assignee: d.assignee };
    if (full && !users.value.length) users.value = await community.accounts();
    if (inbox.value?.rows.find((r) => r.id === id)?.unread !== false) {
      await community.edit(id, { read: d.attention });
      refresh.value++;
    }
  } catch {
    error.value = true;
  }
}
async function apply(ids: number[], change: IssueEdit) {
  busy.value = true;
  error.value = false;
  try {
    for (const id of ids) await community.edit(id, change);
    selected.value = [];
    if (change.toggle_report && ids[0]) {
      const draft = edit.value;
      await open(ids[0]);
      edit.value = draft;
    } else detail.value = undefined;
  } catch {
    error.value = true;
  } finally {
    busy.value = false;
    refresh.value++;
  }
}
const route = useRoute();
if (full)
  watch(
    () => route.query.issue,
    (id) => {
      if (Number(id)) void open(Number(id));
    },
    { immediate: true },
  );
</script>
<template>
  <div v-if="badge" class="relative">
    <button
      type="button"
      class="menu-tool relative grid size-8 place-items-center text-muted hover:text-white"
      :aria-label="$t('community.issues')"
      @click="preview = true"
    >
      <AdminIcon name="issues" class="size-5" /><span
        v-if="inbox?.unread"
        class="absolute -right-1 -top-1 rounded-full bg-red-500 px-1 text-xs font-bold text-white"
        >{{ inbox.unread }}</span
      >
    </button>
  </div>
  <component
    :is="badge ? ModalDialog : 'section'"
    v-if="compact ? error || query.status || inbox?.rows.length : !badge || preview"
    :label="$t('community.issues')"
    class="mb-6 space-y-4" :class="{ 'mt-9': compact }"
    @close="preview = false"
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h2 v-if="!badge" class="text-xl font-semibold">{{ $t("community.issues") }}</h2>
      <RouterLink v-if="!full" class="text-sm text-primary-300" to="/dashboard/issues" @click="preview = false"
        >{{ $t("community.all") }} →</RouterLink
      >
    </div>
    <div class="my-3 flex flex-wrap gap-2">
      <button
        type="button"
        v-for="k in ['unread', ...statuses]"
        :key="k"
        class="rounded-lg border border-outline px-3 py-2 text-sm"
        :class="query.status === k ? 'bg-primary-600' : 'bg-white/5'"
        @click="query.status = query.status === k ? '' : k"
      >
        {{ k === "unread" ? inbox?.unread : (inbox?.totals[k] ?? 0) }} · {{ $t("community." + k) }}
      </button>
    </div>
    <div v-if="full" class="grid grid-cols-2 gap-2 md:grid-cols-4">
      <input class="field-input col-span-2" v-model="query.search" :placeholder="$t('community.search')" />
      <select class="field-input" v-model="query.status">
        <option value="">{{ $t("community.active") }}</option>
        <option v-for="k in ['all', 'unread', ...statuses, 'resolved', 'closed']" :key="k" :value="k">
          {{ $t("community." + k) }}
        </option>
      </select>
      <select class="field-input" v-model="query.category">
        <option value="">{{ $t("community.category") }}</option>
        <option
          v-for="k in ['audio', 'video', 'subtitles', 'playback', 'content', 'metadata', 'other']"
          :key="k"
          :value="k"
        >
          {{ $t("community." + k) }}
        </option>
      </select>
      <select class="field-input" v-model="query.library">
        <option :value="0">{{ $t("dashboard.libraries") }}</option>
        <option v-for="l in libs" :key="l.id" :value="l.id">{{ l.name }}</option>
      </select>
      <select class="field-input" v-model="query.assignee">
        <option :value="0">{{ $t("community.assignee") }}</option>
        <option v-for="u in admins" :key="u.id" :value="u.id">{{ u.username }}</option>
      </select>
      <select class="field-input" v-model="query.priority">
        <option value="">{{ $t("community.priority") }}</option>
        <option v-for="k in ['high', 'normal', 'low']" :key="k" :value="k">{{ $t("community." + k) }}</option>
      </select>
      <select class="field-input" v-model="query.sort">
        <option v-for="k in ['recent', 'old', 'count']" :key="k" :value="k">{{ $t("community." + k) }}</option>
      </select>
    </div>
    <div v-if="selected.length" class="flex gap-2">
      {{ selected.length
      }}<button
        type="button"
        v-for="s in ['working', 'resolved', 'closed'] as const"
        :key="s"
        class="button-secondary"
        :disabled="
          busy || (s === 'working' && inbox?.rows.some((row) => selected.includes(row.id) && row.status === 'obsolete'))
        "
        @click="apply(selected, { status: s })"
      >
        {{ $t("community." + s) }}
      </button>
    </div>
    <div class="divide-y divide-white/10 rounded-xl border border-outline bg-surface">
      <div v-for="row in inbox?.rows" :key="row.id" class="flex items-center gap-3 px-3 hover:bg-white/5">
        <input
          v-if="full && statuses.includes(row.status)"
          type="checkbox"
          v-model="selected"
          :value="row.id"
          :aria-label="row.title"
        />
        <button
          type="button"
          class="flex min-w-0 flex-1 flex-wrap items-center gap-3 py-3 text-left"
          @click="open(row.id)"
        >
          <span class="size-2 rounded-full" :class="row.unread ? 'bg-primary-400' : 'bg-transparent'" />
          <span class="min-w-0 flex-1"
            ><strong class="block truncate">{{ row.title }}</strong
            ><span class="text-sm" :class="row.priority === 'high' ? 'text-red-300' : 'text-muted'"
              >{{ $t("community." + row.category) }} · {{ $t("community." + row.reason) }} {{ row.label }}</span
            ><span v-if="row.ambiguous" class="text-amber-300"> ⚠ {{ $t("community.check") }}</span></span
          >
          <span class="text-right text-xs text-muted"
            >{{ $t("community." + row.status) }} · {{ row.count }}<br />{{
              new Date(row.updated ?? 0).toLocaleString()
            }}</span
          >
        </button>
      </div>
      <p v-if="inbox && !inbox.rows.length" class="p-4 text-muted">{{ $t("community.empty") }}</p>
    </div>
    <div v-if="full" class="flex justify-between">
      <button type="button" v-if="skip" @click="skip -= 30">{{ $t("common.previous") }}</button><button
        type="button"
        v-if="inbox?.rows.length === 30"
        @click="skip += 30"
      >
        {{ $t("common.next") }}
      </button>
    </div>
    <p v-if="error" class="form-error">{{ $t("community.failedRequest") }}</p>
  </component>
  <ModalDialog v-if="detail" :label="detail.title" width="lg" :busy="busy" @close="detail = undefined">
    <div class="space-y-4 text-sm">
      <div class="flex flex-wrap justify-between">
        <strong
          >{{ $t("community." + detail.category) }} · {{ $t("community." + detail.reason) }} {{ detail.label }} ·
          {{ $t("community." + detail.status) }}</strong
        >
        <RouterLink v-if="detail.item_id" :to="'/items/' + detail.item_id" class="text-primary-300"
          >{{ detail.title }} ↗</RouterLink
        >
      </div>
      <code class="block break-all text-muted">{{ detail.version.path }}</code>
      <article v-for="(entry, n) in detail.history" :key="n" class="rounded-lg bg-white/5 p-3">
        <div class="flex flex-wrap justify-between text-xs text-muted">
          <span>{{ entry.author ? entry.author + " · " : "" }}{{ new Date(entry.created).toLocaleString() }}</span>
          <span v-if="entry.action">{{ $t("community." + (entry.action === "replaced" ? "fileReplaced" : entry.action)) }}</span>
        </div>
        <p class="break-words">{{ entry.comment }}</p>
        <p v-if="entry.detail?.note" class="whitespace-pre-line rounded bg-amber-400/10 p-2 text-amber-100">
          {{ $t("community.note") }} · {{ entry.detail.note }}
        </p>
        <p v-if="entry.detail?.reply" class="whitespace-pre-line text-primary-300">
          {{ $t("community.reply") }} · {{ entry.detail.reply }}
        </p>
        <p v-if="entry.diagnostic" class="mt-1 break-words text-xs text-muted">
          {{ [entry.diagnostic.method, entry.diagnostic.track, entry.diagnostic.device].filter(Boolean).join(" · ") }}
        </p>
        <p v-if="entry.diagnostic?.error" class="text-red-300">{{ entry.diagnostic.error }}</p>
        <div v-if="entry.report" class="flex gap-4 py-1 text-primary-300">
          <button type="button" v-if="entry.comment" @click="apply([detail.id], { toggle_report: entry.report })">
            {{ $t(entry.hidden ? "community.show" : "community.hide") }}
          </button>
          <RouterLink
            v-if="entry.position != null && detail.file_id && entry.generation === detail.generation"
            :to="{
              name: 'player',
              params: { id: detail.file_id },
              query: { item: detail.item_id, position: entry.position },
            }"
            >▶ {{ Math.floor(entry.position / 60) }}:{{
              String(Math.floor(entry.position % 60)).padStart(2, "0")
            }}</RouterLink
          >
        </div>
        <details v-if="entry.diagnostic || Object.keys(entry.detail ?? {}).length">
          <summary class="cursor-pointer">
            {{ $t(entry.diagnostic ? "community.diagnostic" : "community.history") }}
          </summary>
          <pre class="whitespace-pre-wrap break-all text-xs text-muted">{{
            JSON.stringify(entry.diagnostic ?? entry.detail, null, 2)
          }}</pre>
        </details>
      </article>
      <template v-if="full">
        <div class="flex flex-wrap gap-3">
          <label class="field-label"
            >{{ $t("community.assignee")
            }}<select class="field-input" v-model="edit.assignee">
              <option :value="null">-</option>
              <option v-for="u in admins" :key="u.id" :value="u.id">{{ u.username }}</option>
            </select></label
          >
          <label class="field-label"
            >{{ $t("community.priority")
            }}<select class="field-input" v-model="edit.priority">
              <option v-for="k in ['high', 'normal', 'low']" :key="k" :value="k">{{ $t("community." + k) }}</option>
            </select></label
          >
          <label class="self-end"><input type="checkbox" v-model="edit.private" /> {{ $t("community.private") }}</label>
        </div>
        <label class="field-label"
          >{{ $t("community.reply") }}<textarea class="field-input" maxlength="1500" v-model="edit.reply" />
        </label>
        <label class="field-label"
          >{{ $t("community.note") }}<textarea class="field-input" maxlength="1500" v-model="edit.note" />
        </label>
      </template>
      <p v-if="error" class="form-error">{{ $t("community.failedRequest") }}</p>
    </div>
    <template #footer>
      <RouterLink
        v-if="!full"
        class="button-primary"
        :to="'/dashboard/issues?issue=' + detail.id"
        @click="detail = undefined"
        >{{ $t("community.edit") }}</RouterLink
      >
      <template v-else>
        <template v-if="statuses.includes(detail.status)"
          ><button
            type="button"
            v-for="s in ['working', 'resolved', 'closed'] as const"
            :key="s"
            class="button-secondary"
            :disabled="busy || s === detail.status || (s === 'working' && detail.status === 'obsolete')"
            @click="apply([detail.id], { ...edit, status: s })"
          >
            {{ $t("community." + s) }}
          </button></template
        >
        <button type="button" class="button-primary" :disabled="busy" @click="apply([detail.id], edit)">
          {{ $t("community.save") }}
        </button></template
      >
    </template>
  </ModalDialog>
</template>
