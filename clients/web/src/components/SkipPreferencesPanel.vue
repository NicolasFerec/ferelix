<script setup lang="ts">
import { onMounted, ref } from "vue";
import { segmentsApi } from "@/api/client";

const prefs = ref<Awaited<ReturnType<typeof segmentsApi.preferences>>>();
const busy = ref(false);
const failed = ref(false);
async function load(save = false) {
    busy.value = true;
    failed.value = false;
    try {
        prefs.value = save && prefs.value ? await segmentsApi.save(prefs.value) : await segmentsApi.preferences();
    } catch {
        failed.value = true;
    } finally {
        busy.value = false;
    }
}
onMounted(() => load());
</script>
<template>
    <section v-if="prefs || failed" class="surface-panel p-6 space-y-4">
        <h2 class="text-lg font-semibold">{{ $t('admin.segments') }}</h2>
        <div v-if="prefs" class="flex flex-wrap gap-5">
            <label v-for="key in (['intro', 'credits'] as const)" :key="key" class="grid gap-1">
                {{ $t(`segments.${key}`) }}
                <select v-model="prefs[key]" class="field-input" :disabled="busy" @change="load(true)">
                    <option v-for="mode in ['ask','auto','off']" :key="mode" :value="mode">{{ $t(`segments.${mode}`) }}</option>
                </select>
            </label>
        </div>
        <p class="text-sm text-gray-400">{{ $t('segments.safety') }}</p>
        <button type="button" v-if="failed" class="button-secondary" @click="load(!!prefs)">{{ $t('segments.failure') }}</button>
    </section>
</template>
