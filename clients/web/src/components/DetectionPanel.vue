<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { type SegmentAction, type SegmentConfig, segmentsApi } from "@/api/client";

const { t } = useI18n();
const status = ref<Awaited<ReturnType<typeof segmentsApi.status>>>();
const draft = ref<SegmentConfig>();
const busy = ref(false);
const failed = ref(false);
const saved = ref(false);
let timer: ReturnType<typeof setInterval>;
async function refresh() {
    try {
        const data = await segmentsApi.status();
        status.value = data;
        draft.value ??= { ...data.config, libraries: data.config.libraries ?? [] };
    } catch {
        failed.value = true;
    }
}
onMounted(() => {
    void refresh();
    timer = setInterval(refresh, 5000);
});
onUnmounted(() => clearInterval(timer));
async function submit(action: SegmentAction = "save", pause = false) {
    if (!draft.value || busy.value || (action === "rescan" && !window.confirm(t("segments.confirm")))) return;
    busy.value = true;
    failed.value = saved.value = false;
    try {
        const body = draft.value;
        draft.value = await segmentsApi.update({ ...body, paused: pause ? !body.paused : body.paused }, action);
        saved.value = true;
        await refresh();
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
        <p v-if="failed" role="alert">{{ t('segments.failure') }}</p>
        <template v-if="status && draft">
            <div class="surface-panel p-5 space-y-3">
                <progress class="w-full" :value="status.done + status.errors" :max="status.done + status.pending + status.errors || 1" />
                <div class="flex flex-wrap gap-5">
                    <span v-for="k in (['done','pending','errors'] as const)" :key="k">{{ t(`segments.${k}`) }} · {{ status[k] }}</span>
                    <span v-for="k in ['intro','credits']" :key="k">{{ t(`segments.${k}`) }} · {{ status.found[k] || 0 }}</span>
                    <span v-if="status.seconds">{{ Math.round(status.done * 3600 / status.seconds) }} {{ t('segments.rate') }}</span>
                </div>
                <p>{{ !status.config.enabled ? t('segments.off') : status.config.paused ? t('segments.paused') : status.playing ? t('segments.playing') : status.devices.join(' · ') || t('segments.idle') }}</p>
                <p v-if="status.last_error" class="text-amber-400">{{ status.last_error }}</p>
            </div>
            <form class="surface-panel p-5" @submit.prevent="submit()" @input="saved=false">
                <fieldset class="space-y-5" :disabled="busy">
                    <div class="flex flex-wrap gap-5">
                        <label v-for="k in (['enabled','intros','credits'] as const)" :key="k">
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
                        <label class="grid gap-1" v-for="k in (['workers','start','end'] as const)" :key="k">
                            {{ t(`segments.${k}`) }}
                            <input class="field-input w-24" type="number" required v-model.number="draft[k]" :min="k==='workers'?1:0" :max="k==='workers'?4:23" />
                        </label>
                    </div>
                    <div class="flex gap-3 flex-wrap items-center">
                        <button type="submit" class="button-primary">{{ t('common.save') }}</button>
                        <button type="button" class="button-secondary" @click="submit('save',true)">{{ t(draft.paused?'segments.resume':'segments.pause') }}</button>
                        <button v-for="action in (['missing','retry','rescan'] as const)" :key="action" type="button"
                            class="button-secondary" @click="submit(action)">{{ t(`segments.${action}`) }}</button>
                        <span v-if="saved" role="status">{{ t('segments.saved') }}</span>
                    </div>
                </fieldset>
            </form>
        </template>
    </section>
</template>
