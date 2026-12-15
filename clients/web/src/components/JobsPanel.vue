<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { type Job, type JobExecution, jobs as jobsApi } from "@/api/client";
import { useToast } from "@/composables/useToast";
import DashboardTable from "./DashboardTable.vue";

const { t, locale } = useI18n();
const toast = useToast();

const jobs = ref<Job[]>([]);
const jobHistory = ref<JobExecution[]>([]);
const pageSize = 20;
const cursors = ref<number[]>([]);
const hasNext = ref(false);
const changingPage = ref(false);
let request: AbortController | undefined;
let pollTimer: ReturnType<typeof setTimeout>;
let disposed = false;
const loading = ref(false);
const error = ref("");
const triggeringJobs = ref(new Set());
const cancellingJobs = ref(new Set());


// Date formatter using browser's Intl API
function formatDate(dateString) {
  if (!dateString) {
    return t("jobs.neverRun");
  }

  try {
    const date = new Date(dateString);
    // Use browser's locale for date/time formatting
    const formatter = new Intl.DateTimeFormat(locale.value, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    });
    return formatter.format(date);
  } catch (err) {
    console.error("Failed to format date:", err);
    return dateString;
  }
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

function truncatePath(path, maxLength = 50) {
  if (!path || path.length <= maxLength) {
    return path;
  }
  const parts = path.split("/");
  if (parts.length <= 2) {
    return `${path.substring(0, maxLength)}...`;
  }
  // Keep first and last parts, truncate middle
  return `${parts[0]}/.../${parts[parts.length - 1]}`;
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

function getStatusClass(status) {
  switch (status) {
    case "running":
      return "bg-blue-100 text-blue-800";
    case "success":
      return "bg-green-100 text-green-800";
    case "failed":
      return "bg-red-100 text-red-800";
    case "cancelled":
      return "bg-orange-100 text-orange-800";
    default:
      return "bg-yellow-100 text-yellow-800";
  }
}

function getHistoryStatusClass(status) {
  switch (status) {
    case "running":
      return "bg-blue-100 text-blue-800";
    case "completed":
      return "bg-green-100 text-green-800";
    case "failed":
      return "bg-red-100 text-red-800";
    case "cancelled":
      return "bg-orange-100 text-orange-800";
    default:
      return "bg-gray-100 text-gray-800";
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

async function refresh(target = cursors.value, initial = false) {
  if (disposed) return;
  clearTimeout(pollTimer);
  request?.abort();
  const controller = new AbortController();
  request = controller;
  const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]);
  loading.value = initial;
  changingPage.value = target !== cursors.value;
  error.value = "";
  try {
    // Older pages stay anchored even when new executions arrive.
    const readHistory = initial || changingPage.value || !target.length ||
      jobHistory.value.some(record => record.status === "running");
    const [scheduled, records] = await Promise.all([
      jobsApi.getJobs(signal),
      readHistory ? jobsApi.getJobHistory(target.at(-1), pageSize + 1, signal) : undefined,
    ]);
    if (controller.signal.aborted) return;
    jobs.value = scheduled;
    if (records) {
      // The bounded server history may have rolled over or been reset.
      if (target.length && !records.length) {
        void refresh([]);
        return;
      }
      cursors.value = target;
      jobHistory.value = records.slice(0, pageSize);
      hasNext.value = records.length > pageSize;
    }
  } catch {
    if (!controller.signal.aborted) error.value = t("jobs.loadFailed");
  } finally {
    if (!controller.signal.aborted) {
      loading.value = false;
      changingPage.value = false;
      const active = jobs.value.some(job => job.status === "running") ||
        jobHistory.value.some(record => record.status === "running");
      if (!document.hidden) pollTimer = setTimeout(() => refresh(), active ? 2000 : 10000);
    }
  }
}

function nextPage() {
  const last = jobHistory.value.at(-1);
  if (last && hasNext.value) void refresh([...cursors.value, last.execution_id]);
}

function visibilityChanged() {
  if (document.hidden) clearTimeout(pollTimer);
  else void refresh();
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
  void refresh([], true);
  document.addEventListener("visibilitychange", visibilityChanged);
});

onBeforeUnmount(() => {
  disposed = true;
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
        @click="refresh(cursors, true)"
        class="mt-4 px-4 py-2 text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 rounded-md"
      >
        {{ $t('common.retry') }}
      </button>
    </div>

    <!-- Scheduled Jobs Section -->
    <div v-else class="mb-8">
      <h3 class="text-xl font-semibold text-white mb-4">{{ $t('jobs.scheduled') }}</h3>

      <!-- Empty state -->
      <div v-if="jobs.length === 0" class="text-center text-gray-400 py-12 bg-surface rounded-lg">
        <p>{{ $t('jobs.noJobs') }}</p>
      </div>

      <!-- Jobs table -->
      <DashboardTable v-else scrollable>
          <thead class="bg-surface-raised">
            <tr>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.name') }}
              </th>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.lastRun') }}
              </th>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.nextRun') }}
              </th>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.statusLabel') }}
              </th>
              <th
                class="px-6 py-3 text-right text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.actions') }}
              </th>
            </tr>
          </thead>
          <tbody class="bg-surface divide-y divide-outline">
            <tr v-for="job in jobs" :key="job.id" class="hover:bg-white/5">
              <td class="px-6 py-4 whitespace-nowrap text-sm font-medium text-white">
                {{ getJobName(job) }}
              </td>
              <td class="px-6 py-4 whitespace-nowrap text-sm text-gray-300">
                {{ formatDate(job.last_run_time) }}
              </td>
              <td class="px-6 py-4 whitespace-nowrap text-sm text-gray-300">
                {{ formatDate(job.next_run_time) }}
              </td>
              <td class="px-6 py-4 whitespace-nowrap">
                <span
                  :class="[
                    'px-2 inline-flex text-xs leading-5 font-semibold rounded-full',
                    getStatusClass(job.status),
                  ]"
                >
                  {{ getStatusLabel(job.status) }}
                </span>
              </td>
              <td class="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                <button type="button"
                  @click="triggerJob(job.id)"
                  :disabled="triggeringJobs.has(job.id)"
                  class="px-4 py-2 bg-primary-600 hover:bg-primary-700 disabled:bg-gray-600 disabled:cursor-not-allowed text-white rounded-md transition-colors text-sm"
                >
                  {{ triggeringJobs.has(job.id) ? $t('jobs.triggering') : $t('jobs.trigger') }}
                </button>
              </td>
            </tr>
          </tbody>
      </DashboardTable>
    </div>

    <!-- Job History Section -->
    <div>
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h3 class="text-xl font-semibold text-white">{{ $t('jobs.history') }}</h3>
        <nav v-if="cursors.length || hasNext" class="flex items-center gap-3" :aria-label="$t('jobs.history')">
          <button type="button" class="button-secondary" :disabled="changingPage || !cursors.length"
            @click="refresh(cursors.slice(0, -1))">{{ $t('common.previous') }}</button>
          <span class="text-sm text-muted" aria-live="polite">{{ $t('jobs.historyPage', { page: cursors.length + 1 }) }}</span>
          <button type="button" class="button-secondary" :disabled="changingPage || !hasNext"
            @click="nextPage">{{ $t('common.next') }}</button>
        </nav>
      </div>

      <!-- Empty state -->
      <div
        v-if="!loading && jobHistory.length === 0"
        class="text-center text-gray-400 py-12 bg-surface rounded-lg"
      >
        <p>{{ $t('jobs.noHistory') }}</p>
      </div>

      <!-- History table -->
      <DashboardTable v-else-if="jobHistory.length" scrollable>
          <thead class="bg-surface-raised">
            <tr>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.name') }}
              </th>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.typeLabel') }}
              </th>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.startedAt') }}
              </th>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.duration') }}
              </th>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.progress') }}
              </th>
              <th
                class="px-6 py-3 text-left text-xs font-medium text-gray-300 uppercase tracking-wider"
              >
                {{ $t('jobs.statusLabel') }}
              </th>
            </tr>
          </thead>
          <tbody class="bg-surface divide-y divide-outline">
            <tr v-for="record in jobHistory" :key="record.execution_id" class="hover:bg-white/5">
              <td class="px-6 py-4 whitespace-nowrap text-sm font-medium text-white">
                {{ getHistoryJobName(record) }}
              </td>
              <td class="px-6 py-4 whitespace-nowrap text-sm text-gray-300">
                <span class="px-2 py-1 rounded-sm text-xs bg-surface-raised text-gray-300">
                  {{ getJobTypeLabel(record.job_type) }}
                </span>
              </td>
              <td class="px-6 py-4 whitespace-nowrap text-sm text-gray-300">
                {{ formatDate(record.started_at) }}
              </td>
              <td class="px-6 py-4 whitespace-nowrap text-sm text-gray-300">
                {{ formatDuration(record.duration_seconds) }}
              </td>
              <td class="px-6 py-4 text-sm">
                <div v-if="record.files_total">
                  <div class="text-gray-300 mb-1">
                    {{ record.files_processed || 0 }} / {{ record.files_total }}
                    {{ $t('jobs.files') }}
                  </div>
                  <div class="w-full bg-surface-raised rounded-full h-2">
                    <div
                      class="bg-primary-600 h-2 rounded-full transition-all duration-300"
                      :style="{
                        width: `${((record.files_processed || 0) / record.files_total) * 100}%`,
                      }"
                    ></div>
                  </div>
                </div>
                <span v-else class="text-gray-500">-</span>
              </td>
              <td class="px-6 py-4">
                <div class="flex items-center justify-between">
                  <div>
                    <span
                      :class="[
                        'px-2 inline-flex text-xs leading-5 font-semibold rounded-full',
                        getHistoryStatusClass(record.status),
                      ]"
                    >
                      {{ getHistoryStatusLabel(record.status) }}
                    </span>
                    <div v-if="record.error" class="mt-1 text-xs text-red-400">
                      {{ record.error }}
                    </div>
                  </div>
                  <button type="button"
                    v-if="record.status === 'running'"
                    @click="cancelJob(record.job_id)"
                    :disabled="cancellingJobs.has(record.job_id)"
                    class="ml-4 px-3 py-1 bg-red-600 hover:bg-red-700 disabled:bg-gray-600 disabled:cursor-not-allowed text-white rounded-md transition-colors text-xs"
                  >
                    {{
                      cancellingJobs.has(record.job_id) ? $t('jobs.cancelling') : $t('jobs.cancel')
                    }}
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
      </DashboardTable>
    </div>
  </div>
</template>
