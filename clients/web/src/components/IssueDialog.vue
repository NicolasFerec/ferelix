<script setup lang="ts">
import { computed, ref, shallowRef, watch } from "vue";
import { community, type IssuePage, type PublicIssue } from "@/api/client";
import ModalDialog from "./ModalDialog.vue";

const props = defineProps<{
  itemId: number;
  fileId?: number | null;
  title?: string;
  issue?: PublicIssue;
  position?: number;
  audio?: number;
  subtitle?: number;
  session?: string | null;
  error?: string | null;
}>();
const emit = defineEmits<{ close: []; saved: [] }>();
const page = shallowRef<IssuePage>();
const category = ref(props.issue?.category ?? (props.error ? "playback" : "audio"));
const reason = ref(props.issue?.reason ?? "");
const file = ref(props.fileId);
const track = ref<number | null>(null);
const comment = ref("");
const include = ref(true);
const distinct = ref(false);
const busy = ref(false);
const failure = ref("");
const reasons = computed(() => page.value?.reasons[category.value] ?? []);
const tracks = computed(() => page.value?.editions.find((e) => e.id === file.value)?.tracks[category.value] ?? {});
const showEdition = computed(() => !props.issue && !props.session && props.position == null && (page.value?.editions.length ?? 0) > 1);
const singleVideoTrack = computed(() => {
  const keys = Object.keys(tracks.value);
  return category.value === "video" && keys.length === 1 ? Number(keys[0]) : null;
});
watch(
  () => props.itemId,
  async (id, _, cleanup) => {
    let stale = false;
    cleanup(() => {
      stale = true;
    });
    try {
      const response = await community.page(id);
      if (stale) return;
      page.value = response;
      file.value = props.fileId ?? response.editions[0]?.id;
    } catch {
      failure.value = "failedRequest";
    }
  },
  { immediate: true },
);
watch(
  reasons,
  (values) => {
    reason.value = props.issue?.reason ?? values[0] ?? "";
  },
  { immediate: true },
);
watch(tracks, (values) => {
  const index =
    props.issue?.status === "obsolete"
      ? undefined
      : (props.issue?.track ??
        (category.value === "audio" ? props.audio : category.value === "subtitles" ? props.subtitle : undefined));
  track.value = singleVideoTrack.value ?? (index != null && index in values ? index : null);
});
const match = computed(() =>
  page.value?.issues.find(
    (i) =>
      i.file_id === file.value && i.category === category.value && i.reason === reason.value && i.track === track.value,
  ),
);
watch(match, () => {
  distinct.value = false;
});
async function save(issue?: PublicIssue) {
  if (busy.value) return;
  busy.value = true;
  try {
    const body = {
      generation: issue?.generation,
      corrected: false,
      file_id: file.value,
      position: include.value ? props.position : undefined,
      track: track.value,
      comment: comment.value,
      session_id: props.session,
      device: navigator.userAgent.slice(0, 256),
      error: props.error?.slice(0, 500) ?? "",
    };
    if (issue) await community.respond(issue.id, body);
    else
      await community.create({
        ...body,
        item_id: props.itemId,
        category: category.value,
        reason: reason.value,
        distinct: distinct.value,
      });
    emit("saved");
    emit("close");
  } catch (e) {
    failure.value = e instanceof Error && e.message === "429" ? "cooldown" : "failedRequest";
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <ModalDialog :label="$t(issue ? 'community.confirm' : 'community.report')" :busy="busy" @close="emit('close')">
    <form class="space-y-4" @submit.prevent="save(issue)" @keydown.stop>
      <strong v-if="title">{{ title }}</strong>
      <label v-if="showEdition" class="field-label"
        >{{ $t("community.edition")
        }}<select class="field-input" v-model="file" required>
          <option v-for="e in page?.editions" :key="e.id" :value="e.id">{{ e.label }}</option>
        </select></label
      >
      <div class="grid gap-3 sm:grid-cols-2">
        <label class="field-label"
          >{{ $t("community.category")
          }}<select class="field-input" v-model="category" :disabled="!!issue">
            <option v-for="(_, k) in page?.reasons" :key="k" :value="k">{{ $t("community." + k) }}</option>
          </select></label
        >
        <label class="field-label"
          >{{ $t("community.reason")
          }}<select class="field-input" v-model="reason" :disabled="!!issue">
            <option v-for="r in reasons" :key="r" :value="r">{{ $t("community." + r) }}</option>
          </select></label
        >
      </div>
      <label v-if="Object.keys(tracks).length && singleVideoTrack == null" class="field-label"
        >{{ $t("community.track")
        }}<select class="field-input" v-model="track" :disabled="!!issue && issue.status !== 'obsolete'">
          <option :value="null">{{ $t("community.none") }}</option>
          <option v-for="(label, index) in tracks" :key="index" :value="Number(index)">{{ label }}</option>
        </select></label
      >
      <label v-if="position != null" class="flex items-center gap-2"
        ><input type="checkbox" v-model="include" />{{ $t("community.position") }} · {{ Math.floor(position / 60) }}:{{
          String(Math.floor(position % 60)).padStart(2, "0")
        }}</label
      >
      <label class="field-label"
        >{{ $t("community.comment")
        }}<textarea
          class="field-input"
          rows="3"
          maxlength="1500"
          v-model="comment"
          :required="!issue && reason === 'other'"
        />
      </label>
      <p class="text-sm text-muted">{{ $t("community.public") }}</p>
      <p v-if="failure" class="form-error" role="alert">{{ $t("community." + failure) }}</p>
      <div v-if="match && !distinct && !issue" class="space-y-3 rounded-lg bg-amber-400/10 p-4">
        <p>{{ $t("community.duplicate") }} {{ match.comments[0] }}</p>
        <button type="button" class="button-primary" :disabled="busy" @click="save(match)">
          {{ $t("community.same") }}
        </button>
        <button type="button" class="button-secondary" @click="distinct = true">{{ $t("community.distinct") }}</button>
      </div>
      <button
        type="submit"
        v-else
        class="button-primary"
        :disabled="!file || !reason || busy || (!issue && reason === 'other' && !comment.trim())"
      >
        {{ $t(issue ? "community.confirm" : "community.send") }}
      </button>
    </form>
  </ModalDialog>
</template>
