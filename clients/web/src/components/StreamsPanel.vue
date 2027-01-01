<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type ActiveStream, items, media, streams as streamsApi } from "@/api/client";
import PosterImage from "@/components/PosterImage.vue";
import { streamRevision } from "@/composables/useActivity";
import { useToast } from "@/composables/useToast";
import ActivityTasks from "./ActivityTasks.vue";
import AdminIcon from "./AdminIcon.vue";
import TrackBadges from "./TrackBadges.vue";

const { t } = useI18n();
const toast = useToast();

const streams = ref<ActiveStream[]>([]);
const loading = ref(false);
const error = ref("");
const stoppingStreams = ref(new Set<string>());
let pollInterval: ReturnType<typeof setInterval> | null = null;

let requestId = 0;
async function loadStreams(showLoading = true) {
    const id = ++requestId;
    if (showLoading) {
        loading.value = true;
    }
    error.value = "";

    try {
        const latest = await streamsApi.getActiveStreams();
        if (id === requestId) streams.value = latest;
    } catch (err) {
        if (id !== requestId) return;
        console.error("Failed to load streams:", err);
        error.value = err.data?.detail || t("streams.loadFailed");
    } finally {
        if (id === requestId) {
            loading.value = false;
        }
    }
}

async function stopStream(streamId: string) {
    const next = new Set(stoppingStreams.value);
    next.add(streamId);
    stoppingStreams.value = next;

    try {
        await streamsApi.stopStream(streamId);
        await loadStreams(false);
        toast.success(t("streams.stopSuccess"));
    } catch (err) {
        console.error("Failed to stop stream:", err);
        const message = err.data?.detail || t("streams.stopFailed");
        error.value = message;
        toast.error(message);
    } finally {
        const updated = new Set(stoppingStreams.value);
        updated.delete(streamId);
        stoppingStreams.value = updated;
    }
}

function formatDuration(seconds?: number | null) {
    if (seconds === null || seconds === undefined) return "-";

    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const remainingSeconds = Math.floor(seconds % 60);

    if (hours > 0) return `${hours}h${String(minutes).padStart(2, "0")}`;
    if (minutes > 0) return `${minutes}m ${remainingSeconds}s`;
    return `${remainingSeconds}s`;
}

function formatBitrate(bitrate?: number | null) {
    if (!bitrate) return "-";
    if (bitrate >= 1_000_000) return `${(bitrate / 1_000_000).toFixed(1)} Mbps`;
    return `${Math.round(bitrate / 1000)} Kbps`;
}

function playbackLabel(stream: ActiveStream) {
    if (stream.play_method === "DirectPlay") return t("streams.playMethods.directPlay");
    if (stream.play_method === "DirectStream") return t("streams.playMethods.directStream");
    if (stream.transcoding_type === "audio-only") return t("streams.playMethods.audioTranscode");
    return t("streams.playMethods.transcode");
}

function decisionLabel(decision?: string | null) {
    switch (decision) {
        case "Direct Play":
            return t("streams.decisions.directPlay");
        case "Direct Stream":
            return t("streams.decisions.directStream");
        case "Transcode":
            return t("streams.decisions.transcode");
        case "Burned in":
            return t("streams.decisions.burnedIn");
        default:
            return decision || "-";
    }
}

const tracks = ["video", "audio", "subtitle"] as const;

function userAgentLabel(stream: ActiveStream) {
    if (!stream.user_agent) return t("streams.unknownClient");
    const match = stream.user_agent.match(
        /(Firefox|Chrome|Safari|Edg|Plex|Ferelix Samsung TV|Ferelix Android TV|Ferelix Android|Ferelix|iPad|iPhone|Android)[/\s]?([0-9.]*)/i,
    );
    return match ? `${match[1]}${match[2] ? ` ${match[2]}` : ""}` : stream.user_agent.slice(0, 42);
}

function progressWidth(stream: ActiveStream) {
    return `${Math.round(stream.progress_percent || 0)}%`;
}

function posterUrl(stream: ActiveStream) {
    if (stream.poster_url) return items.artworkUrl(stream.poster_url);
    return stream.media_file_id ? media.getThumbnailUrl(stream.media_file_id) : "";
}

function initials(name?: string | null) {
    return (name || "?").slice(0, 2).toUpperCase();
}

function streamState(stream: ActiveStream) {
    return stream.is_paused ? t("streams.paused") : stream.is_buffering ? t("player.buffering") : t("streams.playing");
}

watch(streamRevision, (revision, previous) => {
    if (revision != null && previous != null && !document.hidden) void loadStreams(false);
});
let polling = false;
onMounted(() => {
    loadStreams();
    pollInterval = setInterval(() => {
        if (!document.hidden && !loading.value && !polling) {
            polling = true;
            void loadStreams(false).finally(() => {
                polling = false;
            });
        }
    }, 3000);
});

onBeforeUnmount(() => {
    if (pollInterval) {
        clearInterval(pollInterval);
    }
});
</script>

<template>
    <div class="mb-8 flex flex-wrap items-center justify-between gap-3">
        <h1 class="page-heading">{{ t("dashboard.title") }}</h1>
        <slot name="status" />
    </div>
    <div class="mb-4 flex items-center justify-between">
        <h2 class="text-xl font-semibold">{{ t("admin.readings") }}</h2>
        <button
            type="button"
            class="button-icon streams-refresh"
            :title="t('streams.refresh')"
            :aria-label="t('streams.refresh')"
            :disabled="loading"
            @click="loadStreams()"
        >
            <AdminIcon name="scan" class="size-4" :class="{ 'animate-spin': loading }" />
        </button>
    </div>
    <p v-if="error" role="alert" class="mb-4 text-red-300">{{ error }}</p>
    <div v-if="!streams.length && !error" class="surface-panel flex items-center gap-4 p-6 text-muted">
        <AdminIcon name="transcoding" class="size-7" />
        <span>{{ loading ? t("common.loading") : t("streams.empty") }}</span>
    </div>
    <div v-else class="grid grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] items-start gap-4">
        <article v-for="stream in streams" :key="stream.id" class="session surface-panel min-w-0 max-w-[488px] p-4">
            <div class="grid grid-cols-[min(33%,126px)_minmax(0,1fr)] items-start gap-4">
                <div class="aspect-2/3 overflow-hidden rounded-lg"><PosterImage :src="posterUrl(stream)" /></div>
                <div class="info flex min-w-0 flex-col gap-3 text-[13px]">
                    <div>
                        <div
                            class="flex items-center gap-1.5 text-xs font-medium"
                            :class="
                                stream.is_paused
                                    ? 'text-amber-300'
                                    : stream.is_buffering
                                      ? 'text-primary-200'
                                      : 'text-emerald-300'
                            "
                        >
                            <span class="size-1.5 shrink-0 rounded-full bg-current" />{{ streamState(stream) }}
                        </div>
                        <component
                            :is="stream.item_id ? 'RouterLink' : 'div'"
                            :to="stream.item_id ? `/items/${stream.item_id}` : undefined"
                            class="block min-w-0 rounded-sm"
                            :class="stream.item_id && 'hover:underline focus-visible:outline-2 focus-visible:outline-primary-400'"
                        >
                            <h3
                                class="mt-1 line-clamp-2 text-base font-semibold leading-tight tracking-tight [overflow-wrap:anywhere]"
                                :title="stream.media_file_name ?? undefined"
                            >
                                {{ stream.series_title || stream.title || stream.media_file_name || stream.id }}
                            </h3>
                            <p v-if="stream.series_title" class="mt-1 truncate text-muted">
                                S{{ stream.season_number }} · E{{ stream.episode_number }} · {{ stream.title }}
                            </p>
                            <p v-else-if="stream.year" class="mt-1 text-muted">
                                {{ t("admin.movie") }} · {{ stream.year }}
                            </p>
                        </component>
                    </div>
                    <div class="flex items-center gap-2">
                        <span
                            class="grid size-8 shrink-0 place-items-center rounded-full border border-white/10 bg-surface-raised text-xs"
                            >{{ initials(stream.username) }}</span
                        >
                        <div class="min-w-0">
                            <p class="truncate font-semibold">{{ stream.username }}</p>
                            <p class="truncate text-muted">{{ userAgentLabel(stream) }}</p>
                        </div>
                    </div>
                    <div>
                        <div class="h-1.5 overflow-hidden rounded-sm bg-white/15">
                            <div class="h-full bg-primary-400" :style="{ width: progressWidth(stream) }" />
                        </div>
                        <div class="mt-1.5 flex flex-wrap justify-between gap-1 text-xs text-muted tabular-nums">
                            <span
                                >{{ formatDuration(stream.position_seconds) }} /
                                {{ formatDuration(stream.duration) }}</span
                            ><span>{{ progressWidth(stream) }}</span>
                        </div>
                    </div>
                </div>
            </div>
            <div class="mt-4 border-t border-outline pt-3 text-xs [overflow-wrap:anywhere]">
                <details class="group mb-2 text-muted">
                    <summary class="flex cursor-pointer list-none items-center justify-between gap-2 hover:text-white">
                        <strong :class="stream.play_method === 'Transcode' ? 'text-primary-200' : 'text-white'">{{
                            stream.video?.is_hardware && stream.video.decision === "Transcode"
                                ? t("admin.hardware")
                                : playbackLabel(stream)
                        }}</strong>
                        <span class="flex items-center gap-1"
                            >{{ t("admin.details") }}<AdminIcon name="down" class="size-4 group-open:rotate-180"
                        /></span>
                    </summary>
                    <div class="mt-3 space-y-1">
                        <p>{{ stream.media_file_name }}</p>
                        <p>
                            {{ userAgentLabel(stream) }} · {{ stream.client_ip }} ·
                            {{ formatBitrate(stream.current_bitrate) }}
                        </p>
                    </div>
                    <div v-if="stream.acceleration" class="mt-3 space-y-1">
                        <div>{{ $t("streams.acceleration") }}: {{ stream.acceleration.summary }}</div>
                        <div>{{ $t("streams.videoDecode") }}: {{ stream.acceleration.video_decode }}</div>
                        <div>{{ $t("streams.videoEncode") }}: {{ stream.acceleration.video_encode }}</div>
                        <div v-if="stream.acceleration.audio_encode">
                            {{ $t("streams.audioEncode") }}: {{ stream.acceleration.audio_encode }}
                        </div>
                        <div v-if="stream.acceleration.device">
                            {{ $t("streams.device") }}: {{ stream.acceleration.device }}
                        </div>
                        <code
                            v-if="stream.acceleration.ffmpeg_command"
                            class="mt-2 block max-h-28 overflow-auto whitespace-pre-wrap break-all rounded-sm bg-black/50 p-2 text-gray-300"
                        >
                            {{ stream.acceleration.ffmpeg_command }}
                        </code>
                    </div>

                    <button
                        type="button"
                        class="my-2 rounded-md bg-red-700 px-3 py-2 text-white hover:bg-red-600"
                        :disabled="stoppingStreams.has(stream.id)"
                        @click="stopStream(stream.id)"
                    >
                        {{ stoppingStreams.has(stream.id) ? t("streams.stopping") : t("streams.stop") }}
                    </button>
                </details>
                <template v-for="key in tracks" :key="key">
                    <div v-if="stream[key]" class="mt-1 grid grid-cols-[auto_1fr] gap-3 leading-relaxed">
                        <span class="min-w-10 text-muted">{{
                            t(key === "subtitle" ? "streams.subtitles" : "streams." + key)
                        }}</span>
                        <span
                            >{{ stream[key].source_label }}<TrackBadges :technologies="stream[key].technologies" />
                            <strong v-if="stream[key].target_label" class="font-medium text-primary-200"
                                >→ {{ stream[key].target_label }}</strong
                            >
                            <span
                                v-if="
                                    stream[key].decision === 'Burned in' ||
                                    (stream[key].decision === 'Transcode' && !stream[key].target_label)
                                "
                                class="text-primary-200"
                            >
                                · {{ decisionLabel(stream[key].decision) }}</span
                            >
                        </span>
                    </div>
                </template>
            </div>
        </article>
    </div>
    <slot />
    <div class="mt-9 mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 class="text-xl font-semibold">{{ t("activity.title") }}</h2>
        <RouterLink class="button-secondary" to="/dashboard/jobs">{{ t("admin.allJobs") }} ›</RouterLink>
    </div>
    <section class="surface-panel"><ActivityTasks /></section>
</template>
<style scoped>
.session {
    container-type: inline-size;
}
@container (max-width:350px) {
    .info {
        font-size: 12px;
        gap: 10px;
    }
    .info .text-xs {
        font-size: 11px;
    }
}
</style>
