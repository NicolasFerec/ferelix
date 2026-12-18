<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type RemoteConfig, type RemoteSettings, remoteAccess } from "@/api/client";

const { t } = useI18n();
const saved = ref<RemoteSettings>();
const draft = ref<RemoteConfig>();
const busy = ref(false);
const failed = ref(false);
const changed = computed(() => JSON.stringify(saved.value?.config) !== JSON.stringify(draft.value));
const emit = defineEmits<{ dirty: [value: boolean] }>();
watch(changed, value => emit("dirty", value), { immediate: true });
const status = computed(() => saved.value?.status);
let timer: ReturnType<typeof setTimeout>;
let disposed = false;

async function update(action: "read" | "save" | "test") {
    clearTimeout(timer);
    busy.value = true;
    failed.value = false;
    try {
        let data: RemoteSettings | undefined;
        if (action === "save") {
            if (!draft.value || !saved.value) return;
            const config = draft.value.enabled
                ? draft.value
                : { ...saved.value.config, enabled: false, automatic: false };
            data = await remoteAccess.save(config);
        } else {
            data = action === "test" ? await remoteAccess.test() : await remoteAccess.read();
        }
        if (!data) throw new Error();
        if (!changed.value || action === "save") draft.value = { ...data.config };
        saved.value = data;
        if (data.config.enabled && !disposed) {
            timer = setTimeout(() => update("read"), data.status.state === "checking" ? 2000 : 60000);
        }
    } catch {
        failed.value = true;
    } finally {
        busy.value = false;
    }
}
onMounted(() => update("read"));
onUnmounted(() => { disposed = true; clearTimeout(timer); });
</script>

<template>
    <section class="surface-panel space-y-4 p-5 sm:p-6">
        <h3 class="text-lg font-semibold">{{ t("remote.title") }}</h3>
        <p class="text-sm text-gray-400">{{ t("remote.help") }}</p>
        <p v-if="failed" role="alert" class="text-amber-400">{{ t("remote.error") }}
            <button type="button" class="underline" @click="update('read')">{{ t("remote.reload") }}</button>
        </p>
        <form v-if="draft && saved && status" class="space-y-4" @submit.prevent="update('save')">
            <fieldset :disabled="busy" class="space-y-4">
                <label class="flex items-center gap-3"><input type="checkbox" v-model="draft.enabled" />{{ t("remote.enable") }}</label>
                <template v-if="draft.enabled">
                    <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                        <label class="lg:col-span-2">{{ t("remote.domain") }}
                            <input class="mt-1 block w-full rounded-md bg-gray-800 p-2" required maxlength="253" v-model.trim="draft.domain" placeholder="media.example.org" />
                        </label>
                        <label v-for="key in (['proxy_port','public_port'] as const)" :key="key">{{ t(`remote.${key}`) }}
                            <input class="mt-1 block w-full rounded-md bg-gray-800 p-2" type="number" min="1" max="65535" required v-model.number="draft[key]" />
                        </label>
                    </div>
                    <label class="flex items-center gap-3"><input type="checkbox" v-model="draft.automatic" />{{ t("remote.auto") }}</label>
                    <p class="text-sm text-gray-400">{{ t("remote.manualHelp") }}</p>
                </template>
                <div class="rounded-md bg-black/20 p-3 text-sm space-y-1" role="status">
                    <p>{{ t("remote.status") }} · {{ t(`remote.${status.state}`) }} {{ status.protocol }}</p>
                    <p v-if="status.cleanup_failed" class="text-amber-400">{{ t("remote.cleanup") }}</p>
                    <template v-if="saved.config.enabled">
                        <p class="break-all">https://{{ saved.config.domain }}:{{ saved.config.public_port }}</p>
                        <p v-if="status.local">{{ t("remote.gatewayLabel") }} {{ status.gateway }} · TCP {{ status.external || 'WAN' }}:{{ saved.config.public_port }} → {{ status.local }}:{{ saved.config.proxy_port }}</p>
                        <p class="text-gray-400">{{ t("remote.external") }}</p>
                    </template>
                </div>
                <div class="flex flex-wrap gap-3">
                    <button class="rounded-md bg-primary-600 px-4 py-2 text-white disabled:opacity-50" :disabled="!changed" type="submit">{{ t("common.save") }}</button>
                    <button class="rounded-md border border-gray-600 px-4 py-2 disabled:opacity-50" type="button" :disabled="changed || !saved.config.enabled" @click="update('test')">{{ t("remote.test") }}</button>
                </div>
            </fieldset>
        </form>
    </section>
</template>
