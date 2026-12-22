<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { type DashboardLibrary, libraries as libraryApi } from "@/api/client";
import { runningTasks } from "@/composables/useActivity";
import { useToast } from "@/composables/useToast";
import AdminActions from "./AdminActions.vue";
import AdminIcon from "./AdminIcon.vue";
import LibraryRefreshButton from "./LibraryRefreshButton.vue";

const props = defineProps<{ library: DashboardLibrary; nested: string[]; selected: boolean; draggable: boolean; now: number }>();
const emit = defineEmits(["edit", "delete", "scan", "select", "updated"]);
const { t, locale } = useI18n();
const toast = useToast();
const scanning = ref(false);
const task = computed(() =>
    runningTasks.value.find((job) => job.id.startsWith("scan_library_" + props.library.id + "_")),
);
const scannedAt = computed(() => {
    const value = props.library.last_scan_at;
    if (!value) return null;
    const date = new Date(/(Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + "Z");
    if (Number.isNaN(date.getTime())) return null;
    return date;
});
const last = computed(() => {
    const date = scannedAt.value;
    if (!date) return t("admin.never");
    const minutes = Math.max(0, Math.floor((props.now - date.getTime()) / 60000));
    const time = new Intl.RelativeTimeFormat(locale.value, { style: "short" });
    const when =
        minutes < 60
            ? time.format(-minutes, "minute")
            : minutes < 1440
              ? time.format(-Math.floor(minutes / 60), "hour")
              : time.format(-Math.floor(minutes / 1440), "day");
    return t("admin.scanned", { when });
});
async function toggleLibrary() {
    try {
        await libraryApi.updateLibrary(props.library.id, { enabled: !props.library.enabled });
        emit("updated");
    } catch {
        toast.error(t("libraries.updateFailed"));
    }
}
async function handleScan() {
    scanning.value = true;

    try {
        await libraryApi.scanLibrary(props.library.id);
        emit("scan", props.library);
    } catch (err: unknown) {
        console.error("Failed to scan library:", err);
        const apiErr = err as { data?: { detail?: string } };
        toast.error(apiErr.data?.detail || t("libraries.scanFailed"));
    } finally {
        scanning.value = false;
    }
}
</script>
<template>
    <article
        :draggable="draggable"
        class="relative min-w-0 rounded-[13px] border p-4 text-sm"
        :class="
            selected
                ? 'border-primary-400 bg-primary-500/10 ring-1 ring-primary-400'
                : 'border-outline bg-surface hover:border-white/30'
        "
    >
        <button
            type="button"
            class="mb-4 flex w-full flex-wrap items-center gap-x-3 gap-y-4 text-left before:absolute before:inset-0"
            :aria-pressed="selected"
            @click="emit('select')"
        >
            <span v-if="draggable" aria-hidden="true" class="relative z-10 cursor-grab text-lg text-muted active:cursor-grabbing">⠿</span>
            <span
                class="grid size-11 shrink-0 place-items-center rounded-[10px]"
                :class="
                    library.library_type === 'movie'
                        ? 'bg-primary-500/15 text-primary-200'
                        : 'bg-teal-500/15 text-teal-300'
                "
                ><AdminIcon :name="library.library_type === 'movie' ? 'movie' : 'tv_show'" class="size-6"
            /></span>
            <span class="min-w-0 flex-1"
                ><strong class="block truncate text-base">{{ library.name }}</strong
                ><span class="text-xs text-muted">{{
                    t(library.library_type === "movie" ? "admin.movies" : "admin.series", library.title_count ?? 0)
                }}</span></span
            >
            <AdminIcon
                v-if="selected"
                name="check"
                class="ml-auto size-5 self-start rounded-full bg-primary-500 p-0.5 text-white"
            />
            <span v-for="path in library.paths ?? [library.path]" :key="path" class="relative flex min-w-0 basis-full items-center gap-2 text-muted">
                <AdminIcon name="folder" class="size-4 shrink-0" />
                <!-- Clip from the left while preserving the original order of separators and folder names. -->
                <span dir="rtl" class="min-w-0 truncate text-left" :title="path"><bdi dir="ltr">{{ path }}</bdi></span>
            </span>
        </button>
        <div class="flex items-center gap-1 border-t border-outline pt-2">
            <span
                class="mr-1 size-1.5 shrink-0 rounded-full"
                :class="library.enabled ? 'bg-emerald-400' : 'bg-gray-500'"
            />
            <span class="mr-auto truncate text-xs text-muted" :title="scannedAt?.toLocaleString(locale) || last">{{
                !library.enabled ? t("common.disabled") : task ? t("admin.scanning") : last
            }}</span>
            <button
                type="button"
                v-if="library.enabled"
                class="button-icon relative"
                :title="t('libraries.actions.scan')"
                :aria-label="t('libraries.actions.scan') + ' ' + library.name"
                :disabled="scanning || !!task"
                @click="handleScan"
            >
                <AdminIcon name="scan" class="size-4" :class="{ 'animate-spin': scanning || task }" />
            </button>
            <AdminActions :label="t('common.actions') + ' · ' + library.name">
                <button type="button" @click="emit('edit', library)">{{ t("libraries.edit") }}</button>
                <LibraryRefreshButton v-if="library.enabled" :library-id="library.id" />
                <button type="button" @click="toggleLibrary">
                    {{ t(library.enabled ? "admin.disable" : "admin.enable") }}
                </button>
                <button type="button" class="text-red-300" @click="emit('delete', library)">
                    {{ t("common.delete") }}
                </button>
            </AdminActions>
        </div>
        <details v-if="library.scan_error_count" class="relative mt-2 text-xs">
            <summary class="cursor-pointer text-amber-300">{{ t("admin.scanErrors", library.scan_error_count) }}</summary>
            <p class="mt-2 text-muted">{{ t("admin.scanRetry") }}</p>
            <ul class="mt-2 max-h-48 space-y-2 overflow-auto break-all">
                <li v-for="issue in library.scan_issues" :key="issue.path">
                    {{ issue.path }}
                    <span class="block text-muted">{{ issue.error }}</span>
                </li>
            </ul>
        </details>
        <p v-if="library.suspected_episodes" class="mt-1 max-w-sm whitespace-normal text-xs text-amber-300">
            {{ t("libraries.suspectedEpisodes", library.suspected_episodes) }}
            {{ t("libraries.episodeFolders") }}
        </p>
        <p v-if="library.enabled && nested?.length" class="mt-1 max-w-sm whitespace-normal text-xs text-muted">
            {{ t("libraries.nested", { names: nested.join(", ") }) }}
        </p>
    </article>
</template>
