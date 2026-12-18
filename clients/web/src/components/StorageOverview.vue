<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { type StorageVolume, serverStorage } from "@/api/client";

const { t, locale } = useI18n();
const volumes = ref<StorageVolume[]>([]);
const busy = ref(false);
const failed = ref(false);

function capacity(bytes: number) {
    const scale = bytes >= 1e12 ? 4 : bytes >= 1e9 ? 3 : bytes >= 1e6 ? 2 : 1;
    return new Intl.NumberFormat(locale.value, {
        style: "unit", unit: ["byte", "kilobyte", "megabyte", "gigabyte", "terabyte"][scale], maximumFractionDigits: 1,
    }).format(bytes / 1000 ** scale);
}

async function refresh() {
    busy.value = true;
    failed.value = false;
    try {
        volumes.value = await serverStorage();
        if (volumes.value.some(v => v.iops === null && v.free !== null)) volumes.value = await serverStorage(true);
    } catch {
        failed.value = true;
    } finally {
        busy.value = false;
    }
}
onMounted(refresh);
</script>

<template>
    <section class="surface-panel p-5 sm:p-6">
        <header class="flex flex-wrap items-center justify-between gap-3">
            <h2 class="text-xl font-semibold">{{ t("storage.title") }}</h2>
            <slot />
        </header>
        <div aria-live="polite">
            <article v-for="volume in volumes" :key="Object.keys(volume.locations).join()" class="mt-5 space-y-2">
                <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <h3 class="font-medium">{{ Object.keys(volume.locations).map(role => t(`storage.${role}`)).join(" · ") }}</h3>
                    <span v-if="volume.free !== null && volume.total !== null" class="text-sm tabular-nums">
                        {{ t("storage.free", { free: capacity(volume.free), total: capacity(volume.total) }) }}
                    </span>
                    <span v-else class="text-sm text-muted">{{ t("storage.unavailable") }}</span>
                </div>
                <div v-if="volume.total && volume.free !== null" class="h-2 overflow-hidden rounded-full bg-white/10" aria-hidden="true">
                    <div class="h-full rounded-full" :class="volume.free / volume.total < 0.1 ? 'bg-amber-400' : 'bg-primary-400'" :style="{ width: `${(1 - volume.free / volume.total) * 100}%` }" />
                </div>
                <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
                    <span>{{ t(`storage.${volume.medium}`) }}</span>
                    <span v-if="volume.iops !== null">{{ t("storage.speed", { count: volume.iops }) }}</span>
                    <span v-else>{{ t(busy ? "storage.testing" : "storage.noTest") }}</span>
                </div>
                <p v-if="volume.slow" class="rounded-lg bg-amber-400/10 px-3 py-2 text-sm text-amber-200">
                    {{ t(volume.medium === "rotating" ? "storage.hdd" : "storage.slow") }} {{ t("storage.advice") }}
                </p>
                <details class="text-xs text-muted">
                    <summary class="cursor-pointer hover:text-white">{{ t("storage.paths") }}</summary>
                    <dl v-for="(path, role) in volume.locations" :key="role" class="mt-2 flex flex-wrap gap-x-3">
                        <dt>{{ t(`storage.${role}`) }}</dt><dd class="break-all font-mono">{{ path }}</dd>
                    </dl>
                </details>
            </article>
            <p v-if="failed" class="mt-3 text-sm text-amber-200">{{ t("storage.error") }}</p>
            <p v-else-if="busy && !volumes.length" class="mt-3 text-sm text-muted">{{ t("common.loading") }}</p>
        </div>
        <footer class="mt-5 flex items-center justify-between gap-4 text-xs text-muted">
            <p>{{ t("storage.note") }}</p>
            <button type="button" class="shrink-0 text-primary-300 hover:underline" :disabled="busy" @click="refresh">{{ t("common.refresh") }}</button>
        </footer>
    </section>
</template>
