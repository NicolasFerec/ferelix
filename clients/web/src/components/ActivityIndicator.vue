<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import type { ServerActivity } from "@/api/client";
import { runningTasks } from "@/composables/useActivity";
import { useFloatingDropdown } from "@/composables/useFloatingDropdown";

type Task = ServerActivity["tasks"][number];
const { t, te, n } = useI18n();
const route = useRoute();
const panelId = useId();
const { isOpen, triggerRef, menuRef, menuStyle, toggle, close, updateMenuPosition } = useFloatingDropdown({ gap: 12 });

function name(task: Task) {
  if (task.name_key === "jobs.names.scan_library") {
    return t("activity.scan", { library: task.label.replace(/^Library Scanner: /, "") });
  }
  return te(task.name_key) ? t(task.name_key) : task.label;
}

function escape(event: KeyboardEvent) {
  if (isOpen.value && event.key === "Escape") {
    close();
    triggerRef.value?.focus();
  }
}
watch(() => route.fullPath, close);
watch(runningTasks, async tasks => {
  if (!tasks.length) close();
  else if (isOpen.value) { await nextTick(); updateMenuPosition(); }
});
onMounted(() => document.addEventListener("keydown", escape));
onUnmounted(() => document.removeEventListener("keydown", escape));
</script>

<template>
  <button v-if="runningTasks.length" ref="triggerRef" type="button" class="grid size-9 shrink-0 place-items-center rounded-full text-primary-300 hover:bg-white/10 focus-visible:outline-2"
    :class="{ 'bg-white/10': isOpen }" :aria-label="t('activity.title')" :title="t('activity.title')" :aria-controls="panelId" :aria-expanded="isOpen" @click="toggle">
    <span class="size-5 rounded-full border-[2.5px] border-current border-r-transparent motion-safe:animate-spin" aria-hidden="true" />
  </button>
  <Teleport to="body">
    <section v-if="isOpen" :id="panelId" ref="menuRef" :style="menuStyle" :aria-label="t('activity.title')"
      class="fixed z-[90] w-88 overflow-y-auto rounded-2xl border border-white/10 bg-surface shadow-2xl">
      <header class="flex items-center justify-between border-b border-outline px-5 py-4">
        <h2 class="font-semibold text-white">{{ t("activity.title") }}</h2>
        <span class="rounded-full bg-primary-500/15 px-2 text-sm tabular-nums text-primary-300">{{ runningTasks.length }}</span>
      </header>
      <ul class="divide-y divide-white/5">
        <li v-for="task in runningTasks" :key="task.id" class="px-5 py-4">
          <div class="flex items-baseline justify-between gap-3 text-sm">
            <span class="truncate font-medium text-gray-100" :title="name(task)">{{ name(task) }}</span>
            <span v-if="task.total && task.processed != null" class="shrink-0 tabular-nums text-primary-300">{{ Math.floor(task.processed * 100 / task.total) }} %</span>
            <span v-else-if="task.count > 1" class="text-xs tabular-nums text-muted">×{{ task.count }}</span>
          </div>
          <div v-if="task.total && task.processed != null" class="mt-2">
            <div role="progressbar" :aria-label="name(task)" :aria-valuemin="0" :aria-valuenow="task.processed" :aria-valuemax="task.total" class="h-1 overflow-hidden rounded-full bg-white/10">
              <div class="h-full rounded-full bg-primary-400 motion-safe:transition-[width]" :style="{ width: task.processed / task.total * 100 + '%' }" />
            </div>
            <p class="mt-2 text-xs tabular-nums text-muted">{{ t("activity.files", { done: n(task.processed), total: n(task.total) }) }}</p>
          </div>
          <div v-else role="progressbar" :aria-label="name(task)" class="mt-3 h-1 overflow-hidden rounded-full bg-white/10">
            <div class="activity-pulse h-full w-1/3 rounded-full bg-primary-400" />
          </div>
        </li>
      </ul>
    </section>
  </Teleport>
</template>

<style scoped>
@media (prefers-reduced-motion: no-preference) {
  .activity-pulse { animation: slide 1.6s ease-in-out infinite alternate; }
  @keyframes slide { to { transform: translateX(200%); } }
}
</style>
