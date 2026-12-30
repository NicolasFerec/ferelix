<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { type SegmentConfig, segmentsApi } from "@/api/client";

const { t } = useI18n();
const status = ref<Awaited<ReturnType<typeof segmentsApi.status>>>();
const draft = ref<SegmentConfig>();
const limited = ref(false);
const busy = ref(false);
const failed = ref(false);
const saved = ref(false);
async function refresh() {
    failed.value = false;
    try {
        const data = await segmentsApi.status();
        status.value = data;
        if (!draft.value) {
            limited.value = data.config.start !== data.config.end;
            draft.value = {
                ...data.config,
                libraries: data.config.libraries ?? [],
                ...(!limited.value && { start: 1, end: 7 }),
            };
        }
    } catch {
        failed.value = true;
    }
}
onMounted(refresh);
async function submit() {
    if (!draft.value || busy.value) return;
    busy.value = true;
    failed.value = saved.value = false;
    try {
        const config = limited.value ? draft.value : { ...draft.value, start: 0, end: 0 };
        const updated = await segmentsApi.update(config);
        draft.value = { ...updated, start: draft.value.start, end: draft.value.end };
        saved.value = true;
    } catch {
        failed.value = true;
    } finally {
        busy.value = false;
    }
}
</script>
<template>
    <section class="space-y-5">
        <h1 class="text-xl font-semibold">{{ t('admin.segments') }}</h1>
        <RouterLink class="inline-flex text-sm text-primary-300 hover:underline" to="/dashboard/jobs#segments">
            {{ t("segments.viewJobs") }} →
        </RouterLink>
        <p v-if="failed" role="alert">
            <button type="button" class="button-secondary" @click="draft ? submit() : refresh()">{{ t("segments.failure") }}</button>
        </p>
        <template v-if="status && draft">
            <form class="surface-panel p-5" @submit.prevent="submit()" @input="saved=false">
                <fieldset class="space-y-5" :disabled="busy">
                    <div class="flex flex-wrap gap-5">
                        <label><input type="checkbox" v-model="draft.enabled" /> {{ t("segments.enabled") }}</label>
                    </div>
                    <h2 class="font-semibold">{{ t("segments.defaults") }}</h2>
                    <div class="flex flex-wrap gap-5">
                        <label v-for="k in (['intros','credits'] as const)" :key="k">
                            <input type="checkbox" v-model="draft[k]" /> {{ t(`segments.${k}`) }}
                        </label>
                    </div>
                    <p class="text-sm text-gray-400">{{ t('segments.scope') }}</p>
                    <div class="flex flex-wrap gap-5">
                        <label v-for="(name,id) in status.libraries" :key="id">
                            <input type="checkbox" v-model="draft.libraries" :value="Number(id)" /> {{ name }}
                        </label>
                    </div>
                    <div class="flex flex-wrap gap-4">
                        <label class="grid gap-1">{{ t('segments.device') }}
                            <select class="field-input" v-model="draft.acceleration">
                                <option value="auto">{{ t('segments.auto') }}</option><option value="cpu">CPU</option>
                            </select>
                        </label>
                        <label class="grid gap-1">{{ t("segments.workers") }}
                            <input class="field-input w-24" type="number" required v-model.number="draft.workers" min="1" max="4" />
                        </label>
                    </div>
                    <p v-if="draft.acceleration === 'auto'" class="text-sm text-muted">{{ t("segments.gpuScheduling") }}</p>
                    <label class="flex items-center gap-2">
                        <input type="checkbox" data-window v-model="limited" /> {{ t("segments.limitWindow") }}
                    </label>
                    <div v-if="limited" class="flex flex-wrap gap-4">
                        <label class="grid gap-1" v-for="k in (['start','end'] as const)" :key="k">
                            {{ t(`segments.${k}`) }}
                            <input class="field-input w-24" type="number" required v-model.number="draft[k]" min="0" max="23" />
                        </label>
                        <p class="w-full text-sm text-gray-400">{{ t("segments.windowHint") }}</p>
                    </div>
                    <div class="flex gap-3 flex-wrap items-center">
                        <button type="submit" class="button-primary" :disabled="limited && draft.start === draft.end">{{ t('common.save') }}</button>
                        <span v-if="saved" role="status">{{ t('segments.saved') }}</span>
                    </div>
                </fieldset>
            </form>
        </template>
    </section>
</template>
