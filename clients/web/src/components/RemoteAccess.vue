<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type RemoteConfig, type RemoteSettings, remoteAccess } from "@/api/client";

const { t, locale } = useI18n();
const saved = ref<RemoteSettings>();
const draft = ref<RemoteConfig>();
const busy = ref(false);
const failed = ref(false);
const changed = computed(() => JSON.stringify(saved.value?.config) !== JSON.stringify(draft.value));
const props = defineProps<{ wizardFormId?: string }>();
const emit = defineEmits<{ finished: []; busy: [value: boolean] }>();
watch(busy, value => emit("busy", value));
const status = computed(() => saved.value?.status);
const modes = ["local", "external", "ip", "domain", "proxy"] as const;
const mode = computed<typeof modes[number]>({
    get: () => draft.value?.enabled ? draft.value.mode : "local",
    set: value => {
        if (!draft.value || !saved.value) return;
        const initial = saved.value.config;
        if (value === "local") {
            draft.value = { ...initial, enabled: false, automatic: false, accept_terms: false };
        } else if (initial.enabled && value === initial.mode) {
            draft.value = { ...initial };
        } else {
            draft.value = {
                ...initial, enabled: true, mode: value, automatic: value === "ip" || value === "domain",
                public_port: 443, domain: "", public_ip: "", accept_terms: false,
            };
        }
    },
});
const native = computed(() => mode.value === "ip" || mode.value === "domain");
const savedHost = computed(() => saved.value?.config.mode === "proxy" ? saved.value.config.domain : status.value?.hostname);
let timer: ReturnType<typeof setTimeout>;
let disposed = false;

async function update(action: "read" | "save" | "test") {
    if (busy.value) return;
    if (action === "save" && !changed.value) {
        if (props.wizardFormId) emit("finished");
        return;
    }
    clearTimeout(timer);
    busy.value = true;
    failed.value = false;
    try {
        let data: RemoteSettings | undefined;
        if (action === "save") {
            if (!draft.value || !saved.value) return;
            data = await remoteAccess.save(draft.value);
        } else {
            data = action === "test" ? await remoteAccess.test() : await remoteAccess.read();
        }
        if (!data) throw new Error();
        if (!changed.value || action === "save") draft.value = { ...data.config };
        saved.value = data;
        if (action === "save" && props.wizardFormId) emit("finished");
        if (data.config.enabled && data.config.mode !== "external" && !disposed) {
            timer = setTimeout(() => update("read"), ["checking", "issuing"].includes(data.status.state) ? 3000 : 60000);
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
        <form :id="wizardFormId" class="space-y-4" @submit.prevent="update('save')">
            <fieldset v-if="draft && saved && status" :disabled="busy" class="space-y-4">
                <label class="field-label">{{ t("remote.mode") }}
                    <select class="field-input mt-2" v-model="mode">
                        <option v-for="value in modes" :key="value" :value="value">{{ t(`remote.modes.${value}`) }}</option>
                    </select>
                </label>
                <p class="text-sm text-muted">{{ t(`remote.hints.${mode}`) }}</p>
                <template v-if="native || mode === 'proxy'">
                    <div class="grid gap-4 sm:grid-cols-2">
                        <label v-if="mode !== 'ip'" class="field-label">{{ t("remote.domain") }}
                            <input class="field-input mt-1" required maxlength="253" v-model.trim="draft.domain" placeholder="media.example.org" />
                        </label>
                        <label v-else-if="!draft.automatic" class="field-label">{{ t("remote.ipv4") }}
                            <input class="field-input mt-1" required maxlength="15" v-model.trim="draft.public_ip" placeholder="203.0.113.10" />
                        </label>
                        <label v-if="native" class="field-label">{{ t("remote.tlsPort") }}
                            <input class="field-input mt-1" type="number" min="1" max="65535" required v-model.number="draft.tls_port" />
                        </label>
                        <template v-else>
                            <label v-for="key in (['proxy_port','public_port'] as const)" :key="key" class="field-label">{{ t(`remote.${key}`) }}
                                <input class="field-input mt-1" type="number" min="1" max="65535" required v-model.number="draft[key]" />
                            </label>
                        </template>
                    </div>
                    <label class="flex items-center gap-3"><input type="checkbox" v-model="draft.automatic" />{{ t("remote.auto") }}</label>
                    <template v-if="native">
                        <p class="text-sm text-muted">{{ t(draft.automatic ? "remote.nativeAuto" : "remote.nativeManual", { port: draft.tls_port }) }}</p>
                        <label class="flex items-start gap-3 text-sm">
                            <input type="checkbox" class="mt-1" required v-model="draft.accept_terms" />
                            <span>{{ t("remote.accept") }} <a class="text-primary-300 underline" href="https://letsencrypt.org/repository/" target="_blank" rel="noopener noreferrer">{{ t("remote.terms") }}</a></span>
                        </label>
                    </template>
                    <p v-else class="text-sm text-muted">{{ t("remote.manualHelp") }}</p>
                </template>
                <div class="rounded-md bg-black/20 p-3 text-sm space-y-1" role="status">
                    <p>{{ t("remote.status") }} · {{ t(`remote.${status.state}`) }} {{ status.protocol }}</p>
                    <p v-if="status.cleanup_failed" class="text-amber-400">{{ t("remote.cleanup") }}</p>
                    <template v-if="saved.config.enabled && saved.config.mode !== 'external'">
                        <p v-if="savedHost" class="break-all">https://{{ savedHost }}{{ saved.config.public_port === 443 ? "" : `:${saved.config.public_port}` }}</p>
                        <p v-if="status.expires">{{ t("remote.expires", { date: new Date(status.expires).toLocaleString(locale) }) }}</p>
                        <p v-if="status.local">{{ t("remote.gatewayLabel") }} {{ status.gateway }} · TCP {{ status.external || 'WAN' }}:{{ saved.config.public_port }} → {{ status.local }}:{{ saved.config.mode === "proxy" ? saved.config.proxy_port : saved.config.tls_port }}</p>
                        <p class="text-gray-400">{{ t("remote.external") }}</p>
                    </template>
                </div>
                <div class="flex flex-wrap gap-3">
                    <button v-if="!wizardFormId" class="rounded-md bg-primary-600 px-4 py-2 text-white disabled:opacity-50" :disabled="!changed" type="submit">{{ t("common.save") }}</button>
                    <button v-if="saved.config.enabled && saved.config.mode !== 'external'" class="rounded-md border border-gray-600 px-4 py-2 disabled:opacity-50" type="button" :disabled="changed || !saved.config.enabled" @click="update('test')">{{ t("remote.test") }}</button>
                </div>
            </fieldset>
        </form>
    </section>
</template>
