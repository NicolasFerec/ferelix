<script setup lang="ts">
import { ref, shallowRef, watch } from "vue";
import { community, type NoticeDraft } from "@/api/client";
import { communityRevision } from "@/composables/useActivity";
import ModalDialog from "./ModalDialog.vue";

const list = shallowRef<Awaited<ReturnType<typeof community.manage>>>([]);
const users = shallowRef<Awaited<ReturnType<typeof community.accounts>>>([]);
const draft = ref<NoticeDraft>();
const id = ref<number>();
const error = ref(false);
const busy = ref(false);
const targeted = ref(false);
function start(n?: NoticeDraft, key?: number) {
  id.value = key;
  targeted.value = !!n?.recipients.length;
  error.value = false;
  draft.value = n
    ? { ...n, archived: key != null && n.archived, recipients: [...n.recipients] }
    : {
        kind: "info",
        title: "",
        message: "",
        starts: Date.now(),
        expires: null,
        maintenance: null,
        receipt: false,
        reminder: false,
        archived: false,
        recipients: [],
      };
}
function local(ms: number | null) {
  if (!ms) return "";
  return new Date(ms - new Date(ms).getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
async function load() {
  try {
    list.value = await community.manage();
  } catch {
    error.value = true;
  }
}
watch(communityRevision, load, { immediate: true });
void community
  .accounts()
  .then((data) => (users.value = data))
  .catch(() => (error.value = true));
async function save(n: NoticeDraft, key?: number) {
  busy.value = true;
  error.value = false;
  try {
    await community.publish({ ...n, maintenance: n.kind === "maintenance" ? n.maintenance : null }, key);
    draft.value = undefined;
    await load();
  } catch {
    error.value = true;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="space-y-5">
    <header class="flex flex-wrap justify-between gap-3">
      <h1 class="page-heading">{{ $t("dashboard.announcements") }}</h1>
      <button type="button" class="button-primary" @click="start()">+ {{ $t("community.new") }}</button>
    </header>
    <article v-for="n in list" :key="n.id" class="surface-panel space-y-3 p-5">
      <p class="text-sm text-muted">
        {{ $t("community." + n.kind) }} · {{ new Date(n.starts).toLocaleString() }}
        <span v-if="n.expires">→ {{ new Date(n.expires).toLocaleString() }}</span>
        {{ n.archived ? $t("community.archived") : "" }}
      </p>
      <h2 class="text-lg font-semibold">{{ n.title }}</h2>
      <p class="whitespace-pre-wrap break-words">{{ n.message }}</p>
      <details>
        <summary class="cursor-pointer text-sm">
          {{ $t("community.seen") }} · {{ Object.keys(n.seen_by).length }}
        </summary>
        <p v-for="u in users.filter((u) => !n.targeted || n.recipients.includes(u.id))" :key="u.id">
          {{ u.username }} · {{ n.seen_by[u.id] ? new Date(n.seen_by[u.id]!).toLocaleString() : "—" }}
        </p>
      </details>
      <div class="flex flex-wrap gap-2">
        <button type="button" class="button-secondary" @click="start(n, n.id)">
          {{ $t("community.edit") }}</button><button type="button" class="button-secondary" @click="start(n)">
          {{ $t("community.copy") }}</button
        ><button
          type="button"
          class="button-secondary"
          :disabled="busy"
          @click="save({ ...n, archived: !n.archived }, n.id)"
        >
          {{ $t(n.archived ? "community.restore" : "community.archive") }}
        </button>
      </div>
    </article>
    <p v-if="error" class="form-error">{{ $t("community.failedRequest") }}</p>
    <ModalDialog
      v-if="draft"
      :label="$t(id ? 'community.edit' : 'community.new')"
      :busy="busy"
      @close="draft = undefined"
    >
      <form class="space-y-4" @submit.prevent="save({ ...draft, recipients: targeted ? draft.recipients : [] }, id)">
        <select class="field-input" v-model="draft.kind" @change="draft.reminder = draft.kind !== 'info'">
          <option v-for="k in ['info', 'maintenance', 'urgent']" :key="k" :value="k">{{ $t("community." + k) }}</option>
        </select>
        <label class="field-label"
          >{{ $t("community.title") }}<input class="field-input" maxlength="150" v-model="draft.title" required
        /></label>
        <label class="field-label"
          >{{ $t("community.message")
          }}<textarea rows="4" class="field-input" maxlength="3000" v-model="draft.message" required />
        </label>
        <div class="grid gap-3 sm:grid-cols-2">
          <template v-for="k in ['starts', 'expires', 'maintenance'] as const" :key="k">
            <label v-if="k !== 'maintenance' || draft.kind === 'maintenance'" class="field-label"
              >{{ $t("community." + k)
              }}<input
                type="datetime-local"
                class="field-input"
                :value="local(draft[k])"
                :required="k !== 'expires'"
                @change="
                  draft[k] = new Date(($event.target as HTMLInputElement).value).getTime() || 0;
                  if (!draft.expires) draft.expires = null;
                " /></label
          ></template>
        </div>
        <fieldset class="space-y-2">
          <legend class="field-label">{{ $t("community.recipients") }}</legend>
          <label
            ><input type="checkbox" v-model="targeted" :true-value="false" :false-value="true" />
            {{ $t("community.everyone") }}</label
          >
          <div v-if="targeted" class="grid max-h-40 grid-cols-2 overflow-auto">
            <label v-for="u in users" :key="u.id"
              ><input type="checkbox" v-model="draft.recipients" :value="u.id" /> {{ u.username }}</label
            >
          </div>
        </fieldset>
        <label class="block"><input type="checkbox" v-model="draft.receipt" /> {{ $t("community.receipt") }}</label>
        <label class="block"><input type="checkbox" v-model="draft.reminder" /> {{ $t("community.reminder") }}</label>
        <p v-if="error" class="form-error">{{ $t("community.failedRequest") }}</p>
        <button type="submit" class="button-primary" :disabled="busy || (targeted && !draft.recipients.length)">
          {{ $t("community.save") }}
        </button>
      </form>
    </ModalDialog>
  </div>
</template>
