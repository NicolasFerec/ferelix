<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { type HardwareAccelerationStatus, settings } from "@/api/client";
import { codecLabel, gpuCapabilities, gpuName } from "@/services/gpuDisplay";

const { t } = useI18n();
const hardware = ref<HardwareAccelerationStatus>();
const failed = ref(false);
const devices = computed(() => {
    const groups = new Map<string, NonNullable<HardwareAccelerationStatus["devices"]>>();
    for (const device of hardware.value?.devices ?? []) {
        const key = device.physical_id || device.id;
        groups.set(key, [...(groups.get(key) ?? []), device]);
    }
    return Array.from(groups, ([id, group]) => {
        const available = group.filter(device => device.available);
        return { id, name: gpuName(group, t("settings.gpu.generic")), available: available.length > 0, ...gpuCapabilities(group) };
    });
});
onMounted(async () => {
    try {
        hardware.value = await settings.getHardwareTranscodingStatus();
    } catch {
        failed.value = true;
    }
});
</script>

<template>
    <section class="surface-panel space-y-3 p-5 sm:p-6" aria-live="polite">
        <h2 class="text-xl font-semibold">{{ t("onboarding.gpu") }}</h2>
        <p v-if="failed" class="text-sm text-amber-200">{{ t("settings.hardwareTranscoding.loadError") }}</p>
        <p v-else-if="!hardware" class="text-sm text-muted">{{ t("onboarding.detecting") }}</p>
        <p v-else-if="!devices.length" class="text-sm text-muted">{{ t("onboarding.cpu") }}</p>
        <div v-for="device in devices" :key="device.id" class="flex flex-wrap items-center justify-between gap-2">
            <strong class="font-medium">{{ device.name }}</strong>
            <span class="rounded-sm px-3 py-1 text-xs" :class="device.available ? 'bg-emerald-400/10 text-emerald-300' : 'bg-amber-400/10 text-amber-200'">
                {{ t(device.available ? "onboarding.ready" : device.decode.length ? "settings.gpu.decodeOnly" : "onboarding.offline") }}
            </span>
            <div class="flex w-full flex-wrap gap-x-6 text-sm text-muted">
                <template v-for="kind in (['decode', 'encode'] as const)" :key="kind">
                    <span v-if="device[kind].length">{{ t(`settings.hardwareTranscoding.${kind}`) }} · {{ device[kind].map(codecLabel).join(", ") }}</span>
                </template>
            </div>
        </div>
    </section>
</template>
