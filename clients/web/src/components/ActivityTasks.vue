<script setup lang="ts">
import { useI18n } from "vue-i18n";
import type { ServerActivity } from "@/api/client";
import { runningTasks } from "@/composables/useActivity";

type Task = ServerActivity["tasks"][number];
const { t, te, n } = useI18n();
function name(task: Task) {
    if (task.name_key === "jobs.names.scan_library") {
        return t("activity.scan", { library: task.label.replace(/^Library Scanner: /, "") });
    }
    return te(task.name_key) ? t(task.name_key) : task.label;
}
</script>
<template>
    <p v-if="!runningTasks.length" role="status" class="px-5 py-5 text-sm text-muted">{{ t("activity.empty") }}</p>
    <ul v-else class="divide-y divide-white/5">
        <li v-for="task in runningTasks" :key="task.id" class="px-5 py-4">
            <div class="flex items-baseline justify-between gap-3 text-sm">
                <span class="truncate font-medium text-gray-100" :title="name(task)">{{ name(task) }}</span>
                <span v-if="task.total && task.processed != null" class="shrink-0 tabular-nums text-primary-300"
                    ><span class="text-muted">{{ n(task.processed) }}/{{ n(task.total) }} · </span
                    >{{ Math.floor((task.processed * 100) / task.total) }} %</span
                >
                <span v-else-if="task.count > 1" class="text-xs tabular-nums text-muted">×{{ task.count }}</span>
            </div>
            <div v-if="task.total && task.processed != null" class="mt-2">
                <div
                    role="progressbar"
                    :aria-label="name(task)"
                    :aria-valuemin="0"
                    :aria-valuenow="task.processed"
                    :aria-valuemax="task.total"
                    class="h-1 overflow-hidden rounded-full bg-white/10"
                >
                    <div
                        class="h-full rounded-full bg-primary-400 motion-safe:transition-[width]"
                        :style="{ width: `${(task.processed / task.total) * 100}%` }"
                    />
                </div>
            </div>
            <div
                v-else
                role="progressbar"
                :aria-label="name(task)"
                class="mt-3 h-1 overflow-hidden rounded-full bg-white/10"
            >
                <div class="activity-pulse h-full w-1/3 rounded-full bg-primary-400" />
            </div>
        </li>
    </ul>
</template>
<style scoped>
@media (prefers-reduced-motion: no-preference) {
    .activity-pulse {
        animation: slide 1.6s ease-in-out infinite alternate;
    }
    @keyframes slide {
        to {
            transform: translateX(200%);
        }
    }
}
</style>
