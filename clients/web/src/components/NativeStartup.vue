<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { startupApi } from "@/api/client";

const { t } = useI18n();
const enabled = ref<boolean>();
const saving = ref(false);
const failed = ref(false);
let revision = 0;
let timer: number | undefined;

async function refresh() {
    if (saving.value || document.hidden) return;
    const request = ++revision;
    try {
        const status = await startupApi.read();
        if (request !== revision) return;
        enabled.value = status?.enabled;
        failed.value = false;
        if (!status) {
            window.clearInterval(timer);
            window.removeEventListener("focus", refresh);
        }
    } catch {
        if (request === revision) failed.value = true;
    }
}

async function toggle() {
    if (saving.value || enabled.value === undefined) return;
    ++revision;
    saving.value = true;
    try {
        enabled.value = (await startupApi.set(!enabled.value)).enabled;
        failed.value = false;
    } catch {
        failed.value = true;
    } finally {
        saving.value = false;
    }
}

onMounted(() => {
    timer = window.setInterval(refresh, 15000);
    window.addEventListener("focus", refresh);
    refresh();
});
onUnmounted(() => {
    ++revision;
    window.clearInterval(timer);
    window.removeEventListener("focus", refresh);
});
</script>

<template>
    <section v-if="enabled !== undefined || failed" class="surface-panel p-5 sm:p-6">
        <h3 class="text-xl font-semibold text-white mb-2">{{ t("startup.title") }}</h3>
        <label v-if="enabled !== undefined" class="flex items-center justify-between gap-4 text-sm font-medium">
            {{ t("startup.auto") }}
            <button type="button" class="admin-switch shrink-0" role="switch" :aria-label="t('startup.auto')"
                :aria-checked="enabled" :disabled="saving" @click="toggle"></button>
        </label>
        <p v-if="failed" role="alert" class="mt-2 text-sm text-red-400">{{ t("startup.error") }}</p>
        <p v-else class="mt-2 text-sm text-muted">{{ t("startup.hint") }}</p>
    </section>
</template>
