<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type Job, type JobExecution, jobs as jobsApi, type SegmentStatus, segmentsApi } from "@/api/client";
import { useToast } from "@/composables/useToast";
import AdminIcon from "./AdminIcon.vue";
import DetectionJob from "./DetectionJob.vue";

const { t, locale } = useI18n();
const toast = useToast();

const jobs = ref<Job[]>([]);
const detection = ref<SegmentStatus>();
const detectionFailed = ref(false);
const jobHistory = ref<JobExecution[]>([]);
const pageSize = 20;
// Both the API limit and the server's in-memory retention are 100 runs.
const historyLimit = 100;
const sentinel = ref<HTMLElement>();
const observing = typeof IntersectionObserver !== "undefined";
const loadingMore = ref(false);
const hasNext = ref(false);

let request: AbortController | undefined;
let pollTimer: ReturnType<typeof setTimeout>;
let disposed = false;
const loading = ref(false);
const error = ref("");
const triggeringJobs = ref(new Set());
const cancellingJobs = ref(new Set());


const dateFormatter = computed(() => new Intl.DateTimeFormat(locale.value, {
  year: "numeric", month: "short", day: "numeric",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
}));

function formatDate(dateString) {
  if (!dateString) return t("jobs.neverRun");
  const date = new Date(dateString);
  return Number.isNaN(date.getTime()) ? dateString : dateFormatter.value.format(date);
}

const settingsTargets: Record<string, string> = {
  library_scanner: "/dashboard/settings#library_scan_interval_minutes",
  database_maintenance: "/dashboard/settings#cleanup_schedule_hour",
};

function jobIcon(id: string) {
  if (id.startsWith("scan_library_") || id === "library_scanner") return "folderSearch";
  if (id.startsWith("segment_") || id === "segments") return "segments";
  if (id === "metadata_catalogue") return "tag";
  if (id === "transcode_cleanup") return "eraser";
  if (id === "database_maintenance") return "database";
  return "jobs";
}

function getJobName(job) {
  // For scan library jobs, prefer the fallback name which includes library name
  if (job?.name_key === "jobs.names.scan_library" && job?.name) {
    return job.name;
  }

  if (job?.name_key) {
    const translated = t(job.name_key);
    if (translated && translated !== job.name_key) {
      return translated;
    }
  }
  return job?.name || job?.id || "";
}

function getHistoryJobName(record) {
  // For scan library jobs, extract library name/ID and format with translated base name
  // Note: library name itself should NOT be translated, only the base "Library Scanner" part
  if (record?.name_key === "jobs.names.scan_library" && record?.job_name) {
    // Extract library identifier from job_name (format: "Library Scanner: {name_or_id}")
    // This works for both English "Library Scanner: Films" and other languages
    const match = record.job_name.match(/^Library Scanner:\s*(.+)$/);
    if (match) {
      const libraryIdentifier = match[1]; // Keep library name as-is, don't translate
      const translatedBase = t(record.name_key);
      return `${translatedBase}: ${libraryIdentifier}`;
    }
    // Also try to match if it's already in translated format (e.g., "Analyseur de bibliothèque: Films")
    const translatedMatch = record.job_name.match(/^(.+?):\s*(.+)$/);
    if (translatedMatch) {
      // Already has translated format, return as-is
      return record.job_name;
    }
    // Fallback: use the job_name as-is if pattern doesn't match
    return record.job_name;
  }

  if (record?.name_key) {
    const translated = t(record.name_key);
    if (translated && translated !== record.name_key) {
      return translated;
    }
  }
  return record?.job_name || record?.job_id || "";
}

const now = ref(Date.now());
let clockTimer: ReturnType<typeof setInterval>;

function compactTime(seconds: number) {
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.ceil(seconds / 60);
  const hours = Math.floor(minutes / 60);
  return [hours && `${hours}h`, minutes % 60 && `${minutes % 60}m`].filter(Boolean).join(" ");
}

function nextRun(value: string | null) {
  if (!value) return "-";
  const date = new Date(value);
  if (date.toDateString() !== new Date(now.value).toDateString()) return formatDate(value);
  const seconds = Math.ceil((date.getTime() - now.value) / 1000);
  return seconds <= 0 ? t("jobs.now") : t("jobs.inTime", { time: compactTime(seconds) });
}

function frequency(job: Job) {
  if (job.daily_run_time) {
    const date = new Date(job.daily_run_time);
    const time = locale.value.startsWith("fr")
      ? `${date.getHours()}h${String(date.getMinutes()).padStart(2, "0")}`
      : date.toLocaleTimeString(locale.value, { hour: "numeric", minute: "2-digit" });
    return t("jobs.dailyAt", { time });
  }
  const seconds = job.interval_seconds;
  if (!seconds) return "-";
  if (seconds === 60) return t("jobs.everyMinute");
  if (seconds === 3600) return t("jobs.everyHour");
  if (seconds === 86400) return t("jobs.everyDay");
  if (seconds < 3600) return t("jobs.everyMinutes", { count: seconds / 60 });
  return t("jobs.everyInterval", { time: compactTime(seconds) });
}

function getStatusLabel(status) {
  switch (status) {
    case "running":
      return t("jobs.status.running");
    case "success":
      return t("jobs.status.success");
    case "failed":
      return t("jobs.status.failed");
    case "cancelled":
      return t("jobs.status.cancelled");
    default:
      return t("jobs.status.pending");
  }
}

function statusColor(status) {
  switch (status) {
    case "running": return "text-blue-400";
    case "success":
    case "completed": return "text-emerald-400";
    case "failed": return "text-red-400";
    case "cancelled": return "text-orange-400";
    default: return "text-muted";
  }
}

function getHistoryStatusLabel(status) {
  switch (status) {
    case "running":
      return t("jobs.status.running");
    case "completed":
      return t("jobs.status.completed");
    case "failed":
      return t("jobs.status.failed");
    case "cancelled":
      return t("jobs.status.cancelled");
    default:
      return status;
  }
}

function getJobTypeLabel(type) {
  if (type === "background") return t("segments.background");
  if (type === "scheduled") {
    return t("jobs.type.scheduled");
  } else if (type === "one-off") {
    return t("jobs.type.oneOff");
  }
  return type;
}

function formatDuration(seconds) {
  if (seconds === null || seconds === undefined) {
    return "-";
  }

  if (seconds < 1) {
    if (seconds > 0 && seconds < 0.001) return "< 1 ms";
    return `${Math.round(seconds * 1000)} ms`;
  }

  if (seconds < 60) {
    return `${Math.round(seconds)}s`;
  } else if (seconds < 3600) {
    const mins = Math.floor(seconds / 60);
    const secs = Math.round(seconds % 60);
    return `${mins}m ${secs}s`;
  } else {
    const hours = Math.floor(seconds / 3600);
    const mins = Math.floor((seconds % 3600) / 60);
    return `${hours}h ${mins}m`;
  }
}

function addTriggering(jobId) {
  const next = new Set(triggeringJobs.value);
  next.add(jobId);
  triggeringJobs.value = next;
}

function removeTriggering(jobId) {
  const next = new Set(triggeringJobs.value);
  next.delete(jobId);
  triggeringJobs.value = next;
}

function addCancelling(jobId) {
  const next = new Set(cancellingJobs.value);
  next.add(jobId);
  cancellingJobs.value = next;
}

function removeCancelling(jobId) {
  const next = new Set(cancellingJobs.value);
  next.delete(jobId);
  cancellingJobs.value = next;
}

async function refresh(mode: "initial" | "more" | "poll" = "poll") {
  if (disposed) return;
  const append = mode === "more";
  if (append && (!hasNext.value || loadingMore.value)) return;
  clearTimeout(pollTimer);
  request?.abort();
  const controller = new AbortController();
  request = controller;
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]);
  loading.value = mode === "initial";
  loadingMore.value = append;
  error.value = "";
  try {
    // Poll the loaded prefix so older running jobs also update, even after a server restart.
    const count = append ? pageSize : Math.max(1, Math.ceil(jobHistory.value.length / pageSize)) * pageSize;
    const before = append ? jobHistory.value.at(-1)?.execution_id : undefined;
    const [scheduled, records, analysis] = await Promise.all([
      append ? undefined : jobsApi.getJobs(signal),
      jobsApi.getJobHistory(before, Math.min(count + 1, historyLimit), signal),
      append ? undefined : segmentsApi.status(signal).catch(() => null),
    ]);
    if (controller.signal.aborted) return;
    if (scheduled) jobs.value = scheduled;
    if (!append) {
      detectionFailed.value = analysis === null;
      detection.value = analysis ?? undefined;
    }
    const batch = records.slice(0, count);
    jobHistory.value = append ? [...jobHistory.value, ...batch] : batch;
    hasNext.value = records.length > count && jobHistory.value.length < historyLimit;
  } catch {
    if (!controller.signal.aborted) error.value = t("jobs.loadFailed");
  } finally {
    if (!controller.signal.aborted) {
      loading.value = false;
      loadingMore.value = false;
      const active = detection.value?.devices.length || jobs.value.some(job => job.status === "running") ||
        jobHistory.value.some(record => record.status === "running");
      if (!document.hidden) pollTimer = setTimeout(() => refresh(), active ? 2000 : 10000);
    }
  }
}

watch(sentinel, (target, _, onCleanup) => {
  if (!target || !observing) return;
  const observer = new IntersectionObserver(entries => {
    if (target === sentinel.value && entries.some(entry => entry.isIntersecting)) void refresh("more");
  }, { rootMargin: "0px 0px 160px" });
  observer.observe(target);
  onCleanup(() => observer.disconnect());
}, { flush: "post" });

function visibilityChanged() {
  if (document.hidden) clearTimeout(pollTimer);
  else {
    now.value = Date.now();
    void refresh();
  }
}

async function triggerJob(jobId) {
  addTriggering(jobId);

  try {
    await jobsApi.triggerJob(jobId);
    await refresh();
    toast.success(t("jobs.triggerSuccess"));
  } catch (err) {
    console.error("Failed to trigger job:", err);
    toast.error(err.data?.detail || t("jobs.triggerFailed"));
  } finally {
    removeTriggering(jobId);
  }
}

async function cancelJob(jobId) {
  addCancelling(jobId);

  try {
    await jobsApi.cancelJob(jobId);
    await refresh();
    toast.success(t("jobs.cancelSuccess"));
  } catch (err) {
    console.error("Failed to cancel job:", err);
    toast.error(err.data?.detail || t("jobs.cancelFailed"));
  } finally {
    removeCancelling(jobId);
  }
}

onMounted(() => {
  clockTimer = setInterval(() => {
    if (!document.hidden) now.value = Date.now();
  }, 1000);
  void refresh('initial');
  document.addEventListener("visibilitychange", visibilityChanged);
});

onBeforeUnmount(() => {
  disposed = true;
  clearInterval(clockTimer);
  clearTimeout(pollTimer);
  request?.abort();
  document.removeEventListener("visibilitychange", visibilityChanged);
});
</script>

<template>
  <div class="jobs-panel">
    <div class="flex justify-between items-center mb-6">
      <h2 class="page-heading">{{ $t('dashboard.jobs') }}</h2>
    </div>

    <!-- Loading state -->
    <div v-if="loading" class="text-center text-gray-400 py-12">
      {{ $t('common.loading') }}
    </div>

    <!-- Error state -->
    <div v-else-if="error" class="text-center text-red-400 py-12">
      <p>{{ error }}</p>
      <button type="button"
        @click="refresh('initial')"
        class="mt-4 px-4 py-2 text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 rounded-md"
      >
        {{ $t('common.retry') }}
      </button>
    </div>

    <!-- Scheduled Jobs Section -->
    <div v-else class="mb-8">
      <h3 class="text-xl font-semibold text-white mb-4">{{ $t('jobs.scheduled') }}</h3>

      <!-- Empty state -->
      <div v-if="jobs.length === 0 && !detection && !detectionFailed" class="text-center text-gray-400 py-12 bg-surface rounded-lg">
        <p>{{ $t('jobs.noJobs') }}</p>
      </div>

      <div v-else class="scheduled-grid grid gap-4">
        <article v-for="job in jobs" :key="job.id"
          class="flex min-w-0 flex-col rounded-xl border border-outline bg-surface p-4">
          <div class="mb-3 flex items-start justify-between gap-3">
            <h4 class="flex items-start gap-2.5 text-base font-semibold leading-5 text-white">
              <AdminIcon :name="jobIcon(job.id)" class="size-5 text-primary-300" />
              {{ getJobName(job) }}
            </h4>
            <div class="-mr-1.5 -mt-2 flex shrink-0 items-center">
              <RouterLink v-if="settingsTargets[job.id]" :to="settingsTargets[job.id]"
                class="grid size-9 place-items-center rounded-full text-muted transition-colors hover:text-white"
                :title="$t('common.edit')" :aria-label="`${$t('common.edit')} · ${getJobName(job)}`">
                <AdminIcon name="edit" class="size-4" />
              </RouterLink>
              <button type="button" class="grid size-9 shrink-0 cursor-pointer place-items-center rounded-full text-muted transition-colors hover:text-primary-400 disabled:cursor-default disabled:opacity-50"
                :title="$t('jobs.trigger')"
                :aria-label="`${$t('jobs.trigger')} · ${getJobName(job)}`"
                :disabled="triggeringJobs.has(job.id) || job.status === 'running'"
                @click="triggerJob(job.id)">
                <AdminIcon v-if="triggeringJobs.has(job.id)" name="scan" class="size-5 animate-spin" />
                <AdminIcon v-else name="playback" class="size-6" />
              </button>
            </div>
          </div>
          <dl class="mt-auto grid grid-cols-[auto_1fr] items-baseline gap-x-3 gap-y-1.5 text-sm text-muted">
            <dt>{{ $t('jobs.nextRun') }}</dt>
            <dd class="text-right font-medium tabular-nums text-primary-300">
              <time v-if="job.next_run_time" :datetime="job.next_run_time" :title="formatDate(job.next_run_time)">{{ nextRun(job.next_run_time) }}</time>
              <span v-else>-</span>
            </dd>
            <dt>{{ $t('jobs.frequency') }}</dt>
            <dd class="text-right text-gray-200">{{ frequency(job) }}</dd>
          </dl>
          <div class="mt-3 flex flex-wrap items-center justify-between gap-1 border-t border-outline pt-2.5 text-xs text-muted">
            <span :title="$t('jobs.lastRun')">{{ formatDate(job.last_run_time) }}</span>
            <span :class="statusColor(job.status)">{{ getStatusLabel(job.status) }}</span>
          </div>
          <p v-if="job.error" class="mt-2 wrap-anywhere text-xs text-red-400">{{ job.error }}</p>
        </article>
        <template v-if="detection || detectionFailed">
          <DetectionJob v-for="kind in (['intro', 'credits'] as const)" :key="kind" :kind="kind"
            :status="detection?.tasks[kind]" :playing="detection?.playing" @refresh="refresh()" />
        </template>
      </div>
    </div>

    <section class="job-history">
      <h3 class="mb-3 text-xl font-semibold text-white">{{ $t('jobs.history') }}</h3>
      <p v-if="!loading && !jobHistory.length" class="py-6 text-sm text-muted">{{ $t('jobs.noHistory') }}</p>
      <div v-if="jobHistory.length" class="history-header mb-1 px-2 py-1 text-xs font-medium text-muted">
        <span class="pl-6">{{ $t('jobs.name') }}</span>
        <span>{{ $t('jobs.statusLabel') }}</span>
        <span>{{ $t('jobs.startedAt') }}</span>
        <span class="text-right">{{ $t('jobs.duration') }}</span>
        <span class="text-right">{{ $t('jobs.triggerLabel') }}</span>
      </div>
      <ul v-if="jobHistory.length" class="text-sm">
        <li v-for="record in jobHistory" :key="record.execution_id"
          class="history-entry rounded-md px-2 py-2 hover:bg-white/5">
          <span class="flex min-w-0 items-center gap-2">
            <AdminIcon :name="jobIcon(record.job_id)" class="size-4 text-muted" />
            <span class="truncate font-medium text-white" :title="getHistoryJobName(record)">{{ getHistoryJobName(record) }}</span>
          </span>
          <span class="history-status flex items-center gap-2 text-xs">
            <span :class="statusColor(record.status)">{{ getHistoryStatusLabel(record.status) }}</span>
            <button type="button" v-if="record.status === 'running' && record.job_type !== 'background'"
              @click="cancelJob(record.job_id)" :disabled="cancellingJobs.has(record.job_id)"
              class="cursor-pointer text-red-400 hover:text-red-300 disabled:opacity-50">
              {{ cancellingJobs.has(record.job_id) ? $t('jobs.cancelling') : $t('jobs.cancel') }}
            </button>
          </span>
          <time :datetime="record.started_at" class="history-date text-xs tabular-nums text-muted">{{ formatDate(record.started_at) }}</time>
          <span class="history-duration text-right text-xs tabular-nums text-muted" :title="$t('jobs.duration')">{{ formatDuration(record.duration_seconds) }}</span>
          <span class="history-type text-right text-xs text-muted">{{ getJobTypeLabel(record.job_type) }}</span>
          <div v-if="record.files_total" class="col-span-full flex items-center gap-3 pl-6 text-xs text-muted">
            <progress v-if="record.status === 'running'" class="h-1 w-32 accent-primary-500"
              :aria-label="$t('jobs.progress')" :value="record.files_processed || 0" :max="record.files_total" />
            {{ record.files_processed || 0 }} / {{ record.files_total }} {{ $t('jobs.files') }}
          </div>
          <p v-if="record.error" class="col-span-full wrap-anywhere pl-6 text-xs text-red-400">{{ record.error }}</p>
        </li>
      </ul>
      <div v-if="hasNext && !error" class="text-center text-sm text-muted">
        <span v-if="loadingMore" role="status">{{ $t('common.loading') }}</span>
        <div v-else-if="observing" ref="sentinel" class="h-px" aria-hidden="true" />
        <button v-else type="button" class="button-secondary" @click="refresh('more')">{{ $t('common.next') }}</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.jobs-panel,
.job-history {
  container-type: inline-size;
}
.scheduled-grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
@container (min-width: 1340px) {
  .scheduled-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
}
@container (max-width: 670px) {
  .scheduled-grid { grid-template-columns: 1fr; }
}
.history-header,
.history-entry {
  display: grid;
  align-items: center;
  grid-template-columns: minmax(0, 1fr) 9rem 12rem 5rem 8rem;
  gap: 0.25rem 1rem;
}
@container (max-width: 760px) {
  .history-header { display: none; }
  .history-entry {
    grid-template-columns: minmax(0, 1fr) auto auto;
    column-gap: 0.5rem;
  }
  .history-status { grid-column: 2 / -1; grid-row: 1; justify-content: flex-end; }
  .history-date { grid-column: 1; grid-row: 2; padding-left: 1.5rem; }
  .history-type { grid-column: 3; grid-row: 2; }
  .history-duration { grid-column: 2; grid-row: 2; }
}
</style>
