<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { community, reportTargets } from "../api/client";
import { formatTime, type Schema } from "./media";
import { restore } from "./navigation";
import Panel from "./Panel.vue";

const props = defineProps<{
    item: number;
    container?: boolean;
    file?: number;
    position?: number;
    session?: string;
    audio?: number;
    sub?: number;
    failed?: boolean;
}>();
const emit = defineEmits<{ close: [] }>();
const { t } = useI18n();
const targets = ref<Schema["ReportTarget"][]>([]),
    offset = ref(0),
    item = ref(props.item);
const page = ref<Schema["IssuePage"]>(),
    file = ref(props.file),
    category = ref(props.failed ? "playback" : "audio"),
    reason = ref(""),
    track = ref<number | null>(null);
const busy = ref(false),
    error = ref(""),
    comment = ref(""),
    include = ref(true),
    distinct = ref(false);
const tracks = computed(
    () => page.value?.editions.find((e) => e.id === file.value)?.tracks[category.value] ?? {},
);
const match = computed(() =>
    page.value?.issues.find(
        (i) =>
            i.file_id === file.value &&
            i.category === category.value &&
            i.reason === reason.value &&
            i.track === track.value,
    ),
);
watch(match, () => {
    distinct.value = false;
});
watch(tracks, (values) => {
    const index =
        category.value === "audio" ? props.audio : category.value === "subtitles" ? props.sub : undefined;
    track.value =
        index != null && index in values
            ? index
            : category.value === "video" && Object.keys(values).length === 1
              ? Number(Object.keys(values)[0])
              : null;
});
async function load(id?: number, skip = 0) {
    if (busy.value) return;
    busy.value = true;
    error.value = "";
    try {
        if (id) {
            item.value = id;
            const data = await community.page(id);
            page.value = data;
            file.value = props.file ?? data.editions[0]?.id;
            reason.value = data.reasons[category.value]?.[0] ?? "";
        } else {
            targets.value = await reportTargets(props.item, skip);
            offset.value = skip;
        }
    } catch {
        error.value = "error";
    } finally {
        busy.value = false;
        void restore();
    }
}
onMounted(() => load(props.container ? undefined : props.item));
async function send(issue?: Schema["PublicIssue"], corrected = false) {
    if (busy.value) return;
    busy.value = true;
    try {
        const feedback = {
            generation: issue?.generation,
            corrected,
            file_id: issue?.expires ? file.value : (issue?.file_id ?? file.value),
            position: include.value ? props.position : undefined,
            track: issue ? issue.track : track.value,
            comment: comment.value,
            session_id: props.session,
            device: navigator.userAgent.slice(0, 256),
            error: props.failed ? "Playback failed" : "",
        };
        if (issue) await community.respond(issue.id, { ...feedback, generation: issue.generation });
        else
            await community.create({
                ...feedback,
                item_id: item.value,
                category: category.value,
                reason: reason.value,
                distinct: distinct.value,
            });
        emit("close");
    } catch (e) {
        error.value = (e as { status?: number }).status === 429 ? "web.community.cooldown" : "error";
    } finally {
        busy.value = false;
    }
}
</script>
<template>
    <Panel @close="emit('close')">
        <h2>{{ t("web.community.report") }}</h2>
        <template v-if="page">
            <div v-for="i in page.issues" :key="i.id" class="panel-row">
                {{ i.label }} · {{ t("web.community." + i.reason) }} · {{ i.count }}
                <p>{{ i.comments.join(" · ") }} {{ i.reply }}</p>
                <button type="button" @click="send(i)">
                    {{ t(i.expires ? "web.community.persists" : "web.community.confirm") }}
                </button>
                <button type="button" v-if="i.expires" @click="send(i, true)">
                    {{ t("web.community.fixed") }}
                </button>
            </div>
            <label v-if="!props.file"
                >{{ t("web.community.edition")
                }}<select v-model="file">
                    <option v-for="e in page.editions" :key="e.id" :value="e.id">{{ e.label }}</option>
                </select></label
            >
            <label
                >{{ t("web.community.category")
                }}<select v-model="category" @change="reason = page.reasons[category][0]">
                    <option v-for="(_, k) in page.reasons" :key="k" :value="k">
                        {{ t("web.community." + k) }}
                    </option>
                </select></label
            >
            <label
                >{{ t("web.community.reason")
                }}<select v-model="reason">
                    <option v-for="r in page.reasons[category]" :key="r" :value="r">
                        {{ t("web.community." + r) }}
                    </option>
                </select></label
            >
            <label v-if="Object.keys(tracks).length"
                >{{ t("web.community.track")
                }}<select v-model="track">
                    <option :value="null">{{ t("web.community.none") }}</option>
                    <option v-for="(label, n) in tracks" :key="n" :value="Number(n)">{{ label }}</option>
                </select></label
            >
            <button type="button" v-if="position != null" @click="include = !include">
                {{ include ? "✓" : "" }} {{ t("web.community.position") }} {{ formatTime(position) }}
            </button>
            <label>{{ t("web.community.comment") }}<input v-model="comment" maxlength="1500" /></label>
            <p>{{ t("web.community.public") }}</p>
            <template v-if="match && !distinct"
                ><p>{{ t("web.community.duplicate") }}</p>
                <button type="button" @click="send(match)">{{ t("web.community.same") }}</button><button
                    type="button"
                    @click="distinct = true"
                >
                    {{ t("web.community.distinct") }}
                </button></template
            >
            <button type="button" v-else :disabled="busy || !reason" @click="send()">
                {{ t("web.community.send") }}
            </button>
        </template>
        <template v-else
            ><button type="button" v-for="target in targets" :key="target.id" @click="load(target.id)">
                {{ target.title }}
            </button>
            <button type="button" v-if="offset" @click="load(undefined, offset - 50)">{{ t("prev") }}</button>
            <button type="button" v-if="targets.length === 50" @click="load(undefined, offset + 50)">
                {{ t("more") }}
            </button></template
        >
        <p v-if="error" class="error">{{ t(error) }}</p>
    </Panel>
</template>
