<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type LogLine, serverLogs } from "@/api/client";
import { useFloatingDropdown } from "@/composables/useFloatingDropdown";
import { useToast } from "@/composables/useToast";

const { t } = useI18n();
const toast = useToast();

const lines = shallowRef<LogLine[]>([]);

const retainedLines = 2000;
let request: AbortController | undefined;
let searchTimer: number | undefined;
let disposed = false;
let hasOlder = false;
let hasNewer = false;
let end: string | null = null;
const loading = ref(false);
const autoscroll = ref(true);
const logPath = ref("");
const searchQuery = ref("");
const levelOptions = ref(["INFO", "WARNING", "ERROR", "CRITICAL"]);
const channelOptions = ["web", "api", "auth", "scheduler", "scanner", "transcode", "database", "server"];
const selectedLevels = ref<string[]>(["INFO", "WARNING", "ERROR", "CRITICAL"]);
const selectedChannels = ref<string[]>([...channelOptions]);
const logViewport = ref<HTMLElement | null>(null);
let followTimer: number | undefined;

const {
  isOpen: isLevelDropdownOpen,
  triggerRef: levelTriggerRef,
  menuRef: levelMenuRef,
  menuStyle: levelMenuStyle,
  toggle: toggleLevelDropdown,
  close: closeLevelDropdown,
  onTriggerKeydown: onLevelTriggerKeydown,
} = useFloatingDropdown();
const {
  isOpen: isChannelDropdownOpen,
  triggerRef: channelTriggerRef,
  menuRef: channelMenuRef,
  menuStyle: channelMenuStyle,
  toggle: toggleChannelDropdown,
  close: closeChannelDropdown,
  onTriggerKeydown: onChannelTriggerKeydown,
} = useFloatingDropdown();

const activeLevels = computed(() => {
  if (selectedLevels.value.length === levelOptions.value.length) return undefined;
  if (selectedLevels.value.length === 0) return ["__none__"];
  return selectedLevels.value;
});
const activeChannels = computed(() => {
  if (selectedChannels.value.length === channelOptions.length) return undefined;
  if (selectedChannels.value.length === 0) return ["__none__"];
  return selectedChannels.value;
});
const levelSummary = computed(() => {
  if (selectedLevels.value.length === levelOptions.value.length) return t("logs.allLevels");
  if (selectedLevels.value.length === 0) return t("logs.noLevels");
  return selectedLevels.value.join(", ");
});
const channelSummary = computed(() => {
  if (selectedChannels.value.length === channelOptions.length) return t("logs.allChannels");
  if (selectedChannels.value.length === 0) return t("logs.noChannels");
  return selectedChannels.value.map((channel) => t(`logs.channelNames.${channel}`)).join(", ");
});
const areAllLevelsSelected = computed(() => selectedLevels.value.length === levelOptions.value.length);
const areAllChannelsSelected = computed(() => selectedChannels.value.length === channelOptions.length);
const searchTerms = computed(() => normalizeSearchTerms(searchQuery.value));
// Keep a small overscan on both sides and use a single scroll surface for both axes.
const lineHeight = 20;
const overscan = 10;
const scrollTop = ref(0);
const viewportHeight = ref(400);
const logContent = ref<HTMLElement | null>(null);
const widestLine = ref(0);
// Keep horizontal position when a wide message leaves the rendered window.
watch(logContent, (content, _, onCleanup) => {
  if (!content || typeof ResizeObserver === "undefined") return;
  const widthObserver = new ResizeObserver(() => {
    if (content.offsetWidth > (logViewport.value?.clientWidth ?? 0)) {
      widestLine.value = Math.max(widestLine.value, content.offsetWidth);
    }
  });
  widthObserver.observe(content);
  onCleanup(() => widthObserver.disconnect());
});
watch(searchQuery, () => { widestLine.value = 0; });
const windowStart = computed(() => Math.max(0, Math.floor(scrollTop.value / lineHeight) - overscan));
const visibleLines = computed(() =>
  lines.value.slice(windowStart.value, Math.ceil((scrollTop.value + viewportHeight.value) / lineHeight) + overscan),
);

let observer: ResizeObserver | undefined;

function scrollToLineOffset(offset: number) {
  const max = Math.max(0, lines.value.length * lineHeight - viewportHeight.value);
  scrollTop.value = Math.max(0, Math.min(offset, max));
  if (logViewport.value) logViewport.value.scrollTop = scrollTop.value;
}

function trackScroll() {
  const viewport = logViewport.value;
  if (!viewport || viewport.scrollTop === scrollTop.value) return;
  if (autoscroll.value && viewport.scrollTop < scrollTop.value) autoscroll.value = false;
  scrollTop.value = Math.max(0, viewport.scrollTop);
  checkEdges();
}

function measureViewport() {
  const viewport = logViewport.value;
  if (!viewport?.clientHeight) return;
  viewportHeight.value = viewport.clientHeight;
  scrollToLineOffset(autoscroll.value ? Infinity : scrollTop.value);
}

watch(searchQuery, () => {
  request?.abort();
  window.clearTimeout(searchTimer);
  loading.value = true;
  searchTimer = window.setTimeout(loadLogs, 300);
});

function checkEdges() {
  if (loading.value || request || disposed) return;
  const remaining = lines.value.length * lineHeight - viewportHeight.value - scrollTop.value;
  if (hasOlder && scrollTop.value < 400) void fetchLines("older");
  else if (hasNewer && remaining < 400) void fetchLines("newer");
}

function loadLogs() {
  window.clearTimeout(searchTimer);
  request?.abort();
  return fetchLines("reset");
}

async function fetchLines(direction: "reset" | "older" | "newer") {
  const reset = direction === "reset";
  const older = direction === "older";
  const controller = new AbortController();
  request = controller;
  if (reset) loading.value = true;
  try {
    const response = await serverLogs.getLogs({
      limit: 250,
      cursor: reset ? null : older ? lines.value[0]?.before : end,
      forward: direction === "newer",
      search: searchQuery.value.trim(),
      levels: activeLevels.value,
      channels: activeChannels.value,
    }, controller.signal);
    if (controller.signal.aborted) return;
    if (response.expired) {
      if (!reset) await loadLogs();
      return;
    }
    const batch = response.lines;
    logPath.value = response.path;
    let offset = scrollTop.value;
    if (reset) {
      widestLine.value = 0;
      if (logViewport.value) logViewport.value.scrollLeft = 0;
      lines.value = batch;
      hasOlder = response.more;
      hasNewer = false;
      end = response.end;
      offset = Infinity;
    } else if (older) {
      hasOlder = response.more;
      const combined = [...batch, ...lines.value];
      lines.value = combined.slice(0, retainedLines);
      if (combined.length > retainedLines) {
        hasNewer = true;
        end = lines.value.at(-1)?.after ?? null;
      }
      offset += batch.length * lineHeight;
    } else {
      end = response.end;
      hasNewer = response.more;
      if (!batch.length) return;
      const combined = [...lines.value, ...batch];
      const removed = Math.max(0, combined.length - retainedLines);
      lines.value = combined.slice(removed);
      if (removed) hasOlder = true;
      offset = autoscroll.value ? Infinity : offset - removed * lineHeight;
    }
    await nextTick();
    if (controller.signal.aborted) return;
    scrollToLineOffset(offset);
    request = undefined;
    loading.value = false;
    checkEdges();
  } catch (err) {
    if (controller.signal.aborted) return;
    console.error("Failed to load server logs:", err);
    toast.error(t("logs.loadFailed"));
  } finally {
    if (request === controller) {
      request = undefined;
      loading.value = false;
    }
  }
}

async function loadLogConfig(): Promise<void> {
  try {
    const config = await serverLogs.getConfig();
    levelOptions.value = config.levels.length > 0 ? config.levels : ["INFO", "WARNING", "ERROR", "CRITICAL"];
    selectedLevels.value = selectedLevels.value.filter((level) => levelOptions.value.includes(level));
    if (selectedLevels.value.length === 0) {
      selectedLevels.value = [...levelOptions.value];
    }
  } catch (err) {
    console.error("Failed to load server log configuration:", err);
  }
}

function pollTail() {
  if (document.hidden || request || loading.value || !autoscroll.value) return;
  void fetchLines(end ? "newer" : "reset");
}

function setAutoscroll(enabled: boolean): void {
  autoscroll.value = enabled;
  if (enabled) void loadLogs();
}

function toggleLevel(level: string): void {
  if (selectedLevels.value.includes(level)) {
    selectedLevels.value = selectedLevels.value.filter((item) => item !== level);
  } else {
    selectedLevels.value = [...selectedLevels.value, level];
  }
  loadLogs();
}

function selectAllLevels(): void {
  selectedLevels.value = [...levelOptions.value];
  loadLogs();
}

function clearLevels(): void {
  selectedLevels.value = [];
  loadLogs();
}

function toggleAllLevels(): void {
  if (areAllLevelsSelected.value) {
    clearLevels();
    return;
  }
  selectAllLevels();
}

function toggleChannel(channel: string): void {
  if (selectedChannels.value.includes(channel)) {
    selectedChannels.value = selectedChannels.value.filter((item) => item !== channel);
  } else {
    selectedChannels.value = [...selectedChannels.value, channel];
  }
  loadLogs();
}

function selectAllChannels(): void {
  selectedChannels.value = [...channelOptions];
  loadLogs();
}

function clearChannels(): void {
  selectedChannels.value = [];
  loadLogs();
}

function toggleAllChannels(): void {
  if (areAllChannelsSelected.value) {
    clearChannels();
    return;
  }
  selectAllChannels();
}

function levelClass(level: string | null | undefined): string {
  switch (level) {
    case "ERROR":
    case "CRITICAL":
      return "text-red-300";
    case "WARNING":
      return "text-yellow-300";
    case "INFO":
      return "text-blue-200";
    case "DEBUG":
      return "text-gray-400";
    default:
      return "text-gray-300";
  }
}

function logMessage(line: LogLine): string {
  if ("message" in line && typeof line.message === "string") {
    return line.message;
  }
  return line.text;
}

function normalizeSearchTerms(query: string): string[] {
  return query
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
}

function highlightedSegments(value: string | null | undefined) {
  const text = value || "-";
  const terms = searchTerms.value;
  if (terms.length === 0) return [{ text, highlighted: false }];

  const lowerText = text.toLowerCase();
  const ranges: Array<[number, number]> = [];
  for (const term of terms) {
    let index = lowerText.indexOf(term);
    while (index !== -1) {
      ranges.push([index, index + term.length]);
      index = lowerText.indexOf(term, index + Math.max(term.length, 1));
    }

  }

  return buildHighlightedSegments(text, ranges);
}

function buildHighlightedSegments(text: string, ranges: Array<[number, number]>) {
  if (ranges.length === 0) return [{ text, highlighted: false }];

  const mergedRanges: Array<[number, number]> = [];
  for (const [start, end] of ranges.sort((a, b) => a[0] - b[0])) {
    const previous = mergedRanges.at(-1);
    if (previous && start <= previous[1]) {
      previous[1] = Math.max(previous[1], end);
    } else {
      mergedRanges.push([start, end]);
    }
  }

  const segments: Array<{ text: string; highlighted: boolean }> = [];
  let cursor = 0;
  for (const [start, end] of mergedRanges) {
    if (start > cursor) {
      segments.push({ text: text.slice(cursor, start), highlighted: false });
    }
    segments.push({ text: text.slice(start, end), highlighted: true });
    cursor = end;
  }
  if (cursor < text.length) {
    segments.push({ text: text.slice(cursor), highlighted: false });
  }
  return segments;
}

const timestampFormatter = new Intl.DateTimeFormat(undefined, { dateStyle: "short", timeStyle: "medium" });

function formatLogTimestamp(timestamp: string | null | undefined): string {
  if (!timestamp) return "-";
  if (!timestamp.includes("T")) return timestamp;

  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return timestamp;

  return timestampFormatter.format(date);
}

onMounted(async () => {
  if (logViewport.value && typeof ResizeObserver !== "undefined") {
    observer = new ResizeObserver(measureViewport);
    observer.observe(logViewport.value);
  }
  measureViewport();
  await loadLogConfig();
  if (disposed) return;
  await loadLogs();
  if (!disposed) followTimer = window.setInterval(pollTail, 2000);
});

onBeforeUnmount(() => {
  disposed = true;
  request?.abort();
  window.clearTimeout(searchTimer);
  observer?.disconnect();
  window.clearInterval(followTimer);
});
</script>

<template>
  <div class="server-logs-panel flex h-[calc(100dvh-13rem)] min-h-[32rem] flex-col lg:h-[calc(100dvh-9.5rem-1px)]">
    <div class="mb-4 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h2 class="page-heading">{{ $t("logs.title") }}</h2>
        <p class="mt-1 text-sm text-gray-400">{{ $t("logs.subtitle") }}</p>
        <p v-if="logPath" class="mt-2 break-all font-mono text-xs text-gray-500">{{ logPath }}</p>
      </div>
      <label class="relative w-full sm:w-80">
        <span class="sr-only">{{ $t("logs.search") }}</span>
        <svg
          class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-500"
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <path
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2"
            d="m21 21-4.35-4.35m1.1-5.4a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0Z"
          />
        </svg>
        <input
          v-model="searchQuery"
          type="search"
          maxlength="256"
          class="w-full rounded-md border border-gray-600 bg-surface py-2 pl-9 pr-3 text-sm text-white placeholder:text-gray-500"
          :placeholder="$t('logs.search')"
        />
      </label>
    </div>

    <div class="mb-4 flex flex-wrap items-center gap-3">
      <div>
        <button
          ref="levelTriggerRef"
          type="button"
          class="flex min-w-56 cursor-pointer list-none items-center justify-between gap-3 rounded-md border border-outline bg-surface px-3 py-2 text-sm text-white hover:border-gray-600"
          :aria-expanded="isLevelDropdownOpen"
          @click="toggleLevelDropdown"
          @keydown="onLevelTriggerKeydown"
        >
          <span class="truncate">
            <span class="mr-2 text-xs font-semibold uppercase text-gray-500">{{ $t("logs.levels") }}</span>
            {{ levelSummary }}
          </span>
          <span
            class="text-gray-500 transition-transform"
            :class="{ 'rotate-180': isLevelDropdownOpen }"
          >⌄</span>
        </button>
        <Teleport to="body">
          <fieldset
            v-if="isLevelDropdownOpen"
            ref="levelMenuRef" :aria-label="$t('logs.levels')"
            class="fixed z-[1000] w-64 overflow-x-hidden overflow-y-auto rounded-md border border-outline bg-surface p-2 shadow-xl"
            :style="levelMenuStyle"
            @keydown.esc.stop.prevent="closeLevelDropdown"
          >
            <div class="mb-2 border-b border-outline pb-2">
              <button
                type="button"
                class="rounded-sm px-2 py-1 text-xs font-medium text-primary-200 hover:bg-surface-raised hover:text-white"
                @click="toggleAllLevels"
              >
                {{ areAllLevelsSelected ? $t("logs.clearAll") : $t("logs.selectAll") }}
              </button>
            </div>
            <label
              v-for="level in levelOptions"
              :key="level"
              class="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm text-gray-200 hover:bg-surface-raised"
            >
              <input
                type="checkbox"
                class="h-4 w-4 rounded-sm border-gray-600 bg-background text-primary-600 focus:ring-primary-500"
                :checked="selectedLevels.includes(level)"
                @change="toggleLevel(level)"
              />
              <span>{{ level }}</span>
            </label>
          </fieldset>
        </Teleport>
      </div>

      <div>
        <button
          ref="channelTriggerRef"
          type="button"
          class="flex min-w-64 cursor-pointer list-none items-center justify-between gap-3 rounded-md border border-outline bg-surface px-3 py-2 text-sm text-white hover:border-gray-600"
          :aria-expanded="isChannelDropdownOpen"
          @click="toggleChannelDropdown"
          @keydown="onChannelTriggerKeydown"
        >
          <span class="truncate">
            <span class="mr-2 text-xs font-semibold uppercase text-gray-500">{{ $t("logs.channels") }}</span>
            {{ channelSummary }}
          </span>
          <span
            class="text-gray-500 transition-transform"
            :class="{ 'rotate-180': isChannelDropdownOpen }"
          >⌄</span>
        </button>
        <Teleport to="body">
          <fieldset
            v-if="isChannelDropdownOpen"
            ref="channelMenuRef" :aria-label="$t('logs.channels')"
            class="fixed z-[1000] w-72 overflow-x-hidden overflow-y-auto rounded-md border border-outline bg-surface p-2 shadow-xl"
            :style="channelMenuStyle"
            @keydown.esc.stop.prevent="closeChannelDropdown"
          >
            <div class="mb-2 border-b border-outline pb-2">
              <button
                type="button"
                class="rounded-sm px-2 py-1 text-xs font-medium text-primary-200 hover:bg-surface-raised hover:text-white"
                @click="toggleAllChannels"
              >
                {{ areAllChannelsSelected ? $t("logs.clearAll") : $t("logs.selectAll") }}
              </button>
            </div>
            <label
              v-for="channel in channelOptions"
              :key="channel"
              class="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm text-gray-200 hover:bg-surface-raised"
            >
              <input
                type="checkbox"
                class="h-4 w-4 rounded-sm border-gray-600 bg-background text-primary-600 focus:ring-primary-500"
                :checked="selectedChannels.includes(channel)"
                @change="toggleChannel(channel)"
              />
              <span>{{ $t(`logs.channelNames.${channel}`) }}</span>
            </label>
          </fieldset>
        </Teleport>
      </div>
    </div>

    <div class="relative min-h-0 flex-1">
      <!-- biome-ignore lint/a11y/noNoninteractiveTabindex: Allow keyboard scrolling on both axes. -->
      <section tabindex="0"
        ref="logViewport"
        class="log-viewport h-full overflow-auto rounded-md border border-outline bg-black font-mono text-xs text-gray-200"
        :aria-label="t('logs.title')"
        @scroll.passive="trackScroll"
      >
        <div v-if="lines.length === 0" class="py-12 text-center font-sans text-sm text-gray-500">
          {{ loading ? $t("common.loading") : searchTerms.length ? $t("logs.searchNoResults") : $t("logs.empty") }}
        </div>
        <div
          v-else
          ref="logContent"
          class="box-border w-max min-w-full px-2"
          :style="{ height: `${lines.length * lineHeight}px`, paddingTop: `${windowStart * lineHeight}px`, minWidth: `max(100%, ${widestLine}px)` }"
        >
          <div
            v-for="line in visibleLines"
            :key="line.number"
            class="log-line grid whitespace-pre hover:bg-white/5"
            :style="{ height: `${lineHeight}px`, lineHeight: `${lineHeight}px` }"
          >
            <span class="select-none text-right text-gray-600">{{ line.number }}</span>
            <span class="select-none text-gray-500">
              <template v-for="(segment, index) in highlightedSegments(formatLogTimestamp(line.timestamp))" :key="`ts-${line.number}-${index}`">
                <mark v-if="segment.highlighted" class="rounded-sm bg-yellow-300 text-gray-950">{{ segment.text }}</mark>
                <template v-else>{{ segment.text }}</template>
              </template>
            </span>
            <span class="select-none text-gray-500">
              <template v-for="(segment, index) in highlightedSegments(line.channel || 'server')" :key="`ch-${line.number}-${index}`">
                <mark v-if="segment.highlighted" class="rounded-sm bg-yellow-300 text-gray-950">{{ segment.text }}</mark>
                <template v-else>{{ segment.text }}</template>
              </template>
            </span>
            <span class="select-none" :class="levelClass(line.level)">
              <template v-for="(segment, index) in highlightedSegments(line.level)" :key="`lv-${line.number}-${index}`">
                <mark v-if="segment.highlighted" class="rounded-sm bg-yellow-300 text-gray-950">{{ segment.text }}</mark>
                <template v-else>{{ segment.text }}</template>
              </template>
            </span>
            <span :class="levelClass(line.level)">
              <template v-for="(segment, index) in highlightedSegments(logMessage(line))" :key="`msg-${line.number}-${index}`">
                <mark v-if="segment.highlighted" class="rounded-sm bg-yellow-300 text-gray-950">{{ segment.text }}</mark>
                <template v-else>{{ segment.text }}</template>
              </template>
            </span>
          </div>
        </div>
      </section>
      <button
        v-if="!autoscroll"
        type="button"
        class="return-live absolute bottom-5 left-1/2 flex -translate-x-1/2 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-full bg-primary-600 px-3 py-1.5 text-xs font-semibold text-white shadow-lg shadow-black/50 transition-colors hover:bg-primary-500"
        @click="setAutoscroll(true)"
      >
        <svg class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M12 4v15m-6-6 6 6 6-6" />
        </svg>
        {{ t("logs.returnLive") }}
      </button>
    </div>

    <label class="mt-2 flex w-max items-center gap-2 text-sm text-gray-400">
      <input
        type="checkbox"
        class="h-4 w-4 rounded-sm border-gray-600 bg-background text-primary-600 focus:ring-primary-500"
        :checked="autoscroll"
        @change="setAutoscroll(($event.target as HTMLInputElement).checked)"
      />
      <span>{{ $t("logs.autoscroll") }}</span>
    </label>
  </div>
</template>

<style scoped>
.server-logs-panel {
  container-type: inline-size;
}
.log-viewport {
  overflow-anchor: none;
  scrollbar-gutter: stable;
}
.log-line {
  grid-template-columns: 8ch 23ch 12ch 9ch auto;
  column-gap: 2ch;
}
@container (max-width: 960px) {
  .log-line {
    grid-template-columns: 7ch minmax(20ch, max-content) 9ch 8ch auto;
    column-gap: 1ch;
  }
}
</style>
