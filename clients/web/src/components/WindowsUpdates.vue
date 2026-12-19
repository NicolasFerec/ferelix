<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { type WindowsStatus, windowsApi } from "@/api/client";

const { t, locale } = useI18n();
const info = ref<WindowsStatus>();
const failed = ref(false);
const saving = ref(false);
let poll: number | undefined;
let disposed = false;

async function refresh() {
    window.clearTimeout(poll);
    try {
        const status = await windowsApi.status();
        if (!status || disposed) return;
        info.value = status;
        failed.value = false;
    } catch {
        failed.value = true;
    }
    if (!disposed && info.value && ["checking", "installing", "downloading", "waiting"].includes(info.value.status ?? "")) {
        poll = window.setTimeout(refresh, 5000);
    }
}
async function save(action: "save" | "check" | "install") {
    if (!info.value) return;
    saving.value = true;
    try {
        const { automatic } = info.value;
        await windowsApi.configure({ automatic }, action);
        await refresh();
    } catch {
        await refresh();
        failed.value = true;
    } finally {
        saving.value = false;
    }
}
onMounted(refresh);
onUnmounted(() => { disposed = true; window.clearTimeout(poll); });
</script>

<template>
    <section v-if="info" class="surface-panel p-5 sm:p-6">
        <h3 class="text-xl font-semibold text-white mb-2">{{ t("windows.title") }}</h3>
        <p class="text-sm text-muted">{{ t("windows.version", { version: info.version }) }}</p>
        <p class="text-sm text-muted">{{ t(info.version.includes("-") ? "windows.previewChannel" : "windows.stableChannel") }}</p>
        <fieldset :disabled="saving" class="my-4 space-y-3 text-sm">
            <label class="flex flex-wrap items-center justify-between gap-3 font-medium">
                {{ t("windows.auto") }}
                <input v-model="info.automatic" type="checkbox" class="admin-switch" :aria-checked="info.automatic" role="switch" @change="save('save')" />
            </label>
        </fieldset>
        <p class="text-sm text-muted" role="status">{{ t("windows." + (failed ? "error" : info.status)) }}</p>
        <p v-if="info.checkedAt" class="text-sm text-muted">{{ t("windows.last", { time: new Date(info.checkedAt).toLocaleString(locale) }) }}</p>
        <details v-if="info.available" class="mt-3 text-sm">
            <summary class="cursor-pointer">{{ info.available }} · {{ ((info.size ?? 0) / 1048576).toFixed(1) }} MB</summary>
            <p class="mt-2 whitespace-pre-wrap break-words">{{ info.notes }}</p>
        </details>
        <button type="button" class="button-primary mt-4" :disabled="saving || info.status === 'checking' || info.status === 'installing' || info.status === 'downloading'" @click="save(info.status === 'available' ? 'install' : 'check')">
            {{ t(info.status === "available" ? "windows.install" : "windows.check") }}
        </button>
    </section>
</template>
