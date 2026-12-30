<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { activeStreams, runningTasks, streamCount } from "@/composables/useActivity";
import { useFloatingDropdown } from "@/composables/useFloatingDropdown";
import ActivityMedia from "./ActivityMedia.vue";
import ActivityTasks from "./ActivityTasks.vue";

const { t, n } = useI18n();
const route = useRoute();
const panelId = useId();
const { isOpen, triggerRef, menuRef, menuStyle, toggle, close, updateMenuPosition } = useFloatingDropdown({ gap: 12 });

const label = computed(() =>
    [
        t("activity.title"),
        runningTasks.value.length ? t("activity.analysing") : "",
        streamCount.value ? t("admin.sessions", streamCount.value) : "",
        overall.value == null ? "" : `${n(overall.value)} %`,
    ]
        .filter(Boolean)
        .join(" · "),
);

function onEscape(event: KeyboardEvent) {
    if (isOpen.value && event.key === "Escape") {
        close();
        triggerRef.value?.focus();
    }
}
watch(() => route.fullPath, close);
// Keep completed groups in the denominator until this stretch of activity ends.
const finished = ref(0);
const overall = computed(() => {
    let total = finished.value;
    let done = finished.value;
    let measurable = false;
    for (const task of runningTasks.value) {
        if (task.total && task.processed != null) {
            total += task.total;
            done += task.processed;
            measurable = true;
        } else {
            total += task.count;
        }
    }
    return measurable && total ? Math.min(100, Math.floor((done * 1000) / total) / 10) : null;
});
watch(runningTasks, (tasks, previous) => {
    if (!tasks.length) finished.value = 0;
    else {
        const active = new Set(tasks.map((task) => task.id));
        for (const task of previous) {
            // A detector can yield its worker to the other queue mid-season.
            // Its total spans the whole library, so leaving the menu isn't completion.
            if (!active.has(task.id) && !task.id.startsWith("segment_")) finished.value += task.total || task.count;
        }
    }
});
watch([runningTasks, activeStreams], async () => {
    if (isOpen.value) {
        await nextTick();
        updateMenuPosition();
    }
});
onMounted(() => document.addEventListener("keydown", onEscape));
onUnmounted(() => document.removeEventListener("keydown", onEscape));
</script>

<template>
    <button
        ref="triggerRef"
        type="button"
        :class="streamCount ? 'text-primary-300' : 'text-muted'"
        class="menu-tool flex h-9 min-w-9 shrink-0 items-center justify-center gap-1.5 rounded-sm hover:text-white aria-expanded:text-white focus-visible:outline-2"
        :aria-label="label"
        :title="label"
        :aria-controls="panelId"
        :aria-expanded="isOpen"
        @click="toggle"
    >
        <svg
            v-if="!runningTasks.length"
            class="size-5"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
        >
            <path d="M2 12h5l3-9 4 18 3-9h5" />
        </svg>
        <svg
            v-else
            class="size-6 text-primary-300"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2.5"
            aria-hidden="true"
        >
            <g transform="rotate(-90 12 12)">
                <circle cx="12" cy="12" r="9" opacity=".2" />
                <!-- Start a fresh arc when the spinner stops, then animate only progress updates. -->
                <circle
                    :key="overall == null ? 'spinner' : 'progress'"
                    cx="12"
                    cy="12"
                    r="9"
                    pathLength="100"
                    :stroke-linecap="overall === 0 ? 'butt' : 'round'"
                    :stroke-dasharray="overall == null ? '28 72' : `${overall} 100`"
                    :class="
                        overall == null ? 'activity-arc' : 'motion-safe:transition-[stroke-dasharray]'
                    "
                />
            </g>
        </svg>
        <span v-if="streamCount" class="text-sm font-semibold tabular-nums">{{ streamCount }}</span>
    </button>
    <Teleport to="body">
        <section
            v-if="isOpen"
            :id="panelId"
            ref="menuRef"
            :style="menuStyle"
            :aria-label="t('activity.title')"
            class="fixed z-[90] w-88 overflow-y-auto rounded-2xl border border-white/10 bg-surface shadow-2xl"
        >
            <header class="flex items-center justify-between border-b border-outline px-5 py-4">
                <h2 class="font-semibold text-white">{{ t("activity.title") }}</h2>
                <span v-if="overall != null" class="text-sm font-semibold tabular-nums text-primary-300"
                    >{{ n(overall) }} %</span
                >
            </header>
            <div v-if="streamCount" class="border-b border-outline px-5 py-3 text-sm">
                <RouterLink class="text-primary-300 hover:text-white" to="/dashboard" @click="close">
                    {{ t("admin.sessions", streamCount) }} ›
                </RouterLink>
                <ul v-if="activeStreams.length" class="mt-2 space-y-2">
                    <li v-for="stream in activeStreams" :key="stream.id" class="flex items-start gap-2">
                        <span
                            class="mt-1.5 size-2 shrink-0 rounded-full"
                            :class="stream.is_paused ? 'bg-amber-300' : stream.is_buffering ? 'bg-primary-300' : 'bg-emerald-300'"
                            role="img"
                            :aria-label="stream.is_paused ? t('streams.paused') : stream.is_buffering ? t('player.buffering') : t('streams.playing')"
                        />
                        <ActivityMedia :target="stream" @navigate="close" />
                    </li>
                </ul>
            </div>
            <ActivityTasks v-if="runningTasks.length || !streamCount" @navigate="close" />
        </section>
    </Teleport>
</template>

<style scoped>
@media (prefers-reduced-motion: no-preference) {
    /* Move the dash along the fixed path, one circumference per cycle. */
    .activity-arc {
        animation: follow-ring 1s linear infinite;
    }
    @keyframes follow-ring {
        to {
            stroke-dashoffset: -100;
        }
    }
}
</style>
