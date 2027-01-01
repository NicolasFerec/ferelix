<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type RemoteConfig, type RemoteSettings, remoteAccess } from "@/api/client";
import CopyAddress from "@/components/CopyAddress.vue";

const { t, locale } = useI18n();
const saved = ref<RemoteSettings>();
const draft = ref<RemoteConfig>();
const busy = ref(false);
const failed = ref(false);
const changed = computed(() => JSON.stringify(saved.value?.config) !== JSON.stringify(draft.value));
const props = defineProps<{ wizardFormId?: string; complete?: boolean }>();
const emit = defineEmits<{ finished: []; busy: [value: boolean] }>();
watch(busy, value => emit("busy", value || !saved.value));
const status = computed(() => saved.value?.status);
const modes = ["local", "external", "ip", "domain", "proxy"] as const;
const mode = computed<typeof modes[number]>({
    get: () => draft.value?.enabled ? draft.value.mode : "local",
    set: value => {
        if (!draft.value || !saved.value) return;
        const initial = { ...saved.value.config, discovery_enabled: draft.value.discovery_enabled,
            lan_port: draft.value.lan_port, public_url: draft.value.public_url };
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
const remoteModes = ["ip", "domain", "external", "proxy"] as const;
const previousRemote = ref<RemoteConfig>();
const wantsRemote = computed({
    get: () => mode.value !== "local",
    set: (enabled: boolean) => {
        if (!enabled) {
            previousRemote.value = draft.value;
            mode.value = "local";
        } else if (previousRemote.value) {
            draft.value = { ...previousRemote.value, discovery_enabled: draft.value?.discovery_enabled,
                lan_port: draft.value?.lan_port };
        } else {
            mode.value = "ip";
        }
    },
});
const showStatus = computed(() => !props.wizardFormId || (wantsRemote.value && !changed.value));
const native = computed(() => mode.value === "ip" || mode.value === "domain");
const previewIp = ref<string | null>();
const previewing = computed(() => !!props.wizardFormId && !props.complete && changed.value
    && mode.value === "ip" && draft.value?.automatic === true);
watch(previewing, (enabled, _, onCleanup) => {
    previewIp.value = undefined;
    if (!enabled) return;
    const controller = new AbortController();
    const delay = setTimeout(async () => {
        try {
            const ip = await remoteAccess.preview(controller.signal);
            if (!controller.signal.aborted) previewIp.value = ip || null;
        } catch {
            if (!controller.signal.aborted) previewIp.value = null;
        }
    }, 400);
    onCleanup(() => {
        clearTimeout(delay);
        controller.abort();
    });
});
const externalUrl = computed(() => {
    const value = draft.value?.public_url?.trim();
    if (!value || /[\s\\?#@]/.test(value)) return "";
    try {
        const url = new URL(value.includes("://") ? value : `https://${value}`);
        const normalized = url.href.replace(/\/+$/, "");
        return url.protocol === "https:" && url.port !== "0" && normalized.length <= 512 ? normalized : "";
    } catch {
        return "";
    }
});
const invalidAddress = computed(() => mode.value === "external" && !externalUrl.value &&
    !!(draft.value?.public_url || draft.value?.discovery_enabled));
const serverUrl = computed(() => {
    const config = draft.value;
    if (!config?.enabled) return "";
    if (config.mode === "external") return externalUrl.value;
    const host = config.mode === "ip"
        ? (config.automatic ? (previewing.value ? previewIp.value : !changed.value && status.value?.hostname) : config.public_ip)
        : config.domain;
    if (!host || !config.public_port || config.public_port < 1 || config.public_port > 65535) return "";
    if (config.mode === "ip" ? !/^(?:\d{1,3}\.){3}\d{1,3}$/.test(host) : !/^[a-z0-9.-]+\.[a-z]{2,63}$/i.test(host)) return "";
    return `https://${host}${config.public_port === 443 ? "" : `:${config.public_port}`}`;
});
const currentOrigin = window.location.origin;
const loopback = /^(localhost|127\..*|\[::1\]|0\.0\.0\.0)$/i.test(window.location.hostname);
const address = computed(() => {
    if (serverUrl.value) return serverUrl.value;
    if (!props.complete || loopback) return "";
    if (!wantsRemote.value || (mode.value === "external" && window.location.protocol === "https:")) return currentOrigin;
    return "";
});
let timer: ReturnType<typeof setTimeout>;
let disposed = false;

async function update(action: "read" | "save" | "test") {
    if (busy.value) return;
    if (action === "save" && (!saved.value || props.complete)) return;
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
            if (!draft.value || !saved.value || invalidAddress.value) return;
            const config = { ...draft.value };
            if (mode.value === "external") config.public_url = externalUrl.value;
            else config.public_url = saved.value.config.public_url;
            if (mode.value !== "local") config.lan_port = saved.value.config.lan_port;
            data = await remoteAccess.save(config);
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
        <h3 v-if="!wizardFormId" class="text-lg font-semibold">{{ t("remote.title") }}</h3>
        <p v-if="!wizardFormId" class="text-sm text-gray-400">{{ t("remote.help") }}</p>
        <p v-if="failed" role="alert" class="text-amber-400">{{ t("remote.error") }}
            <button type="button" class="underline" @click="update('read')">{{ t("remote.reload") }}</button>
        </p>
        <form :id="wizardFormId" class="space-y-4" @submit.prevent="update('save')">
            <fieldset v-if="draft && saved && status" :disabled="busy" class="space-y-4">
                <div v-if="!complete" class="space-y-4">
                    <fieldset v-if="wizardFormId" class="grid gap-3 sm:grid-cols-2">
                        <legend class="sr-only">{{ t("onboarding.remoteTitle") }}</legend>
                        <label v-for="choice in [false, true]" :key="String(choice)"
                            class="flex cursor-pointer items-start gap-3 rounded-lg border p-4 focus-within:ring-2 focus-within:ring-primary-400"
                            :class="wantsRemote === choice ? 'border-primary-500 bg-primary-600/10' : 'border-gray-700 hover:border-gray-500'">
                            <input type="radio" name="remote-access" :value="choice" v-model="wantsRemote" class="mt-1 accent-primary-500" />
                            <span>
                                <span class="block font-semibold">{{ t(choice ? "onboarding.remoteYes" : "onboarding.remoteNo") }}</span>
                                <span class="mt-1 block text-sm text-muted">{{ t(choice ? "onboarding.remoteAway" : "onboarding.remoteHome") }}</span>
                            </span>
                        </label>
                    </fieldset>
                    <p v-if="wizardFormId && !wantsRemote && saved.config.enabled" class="text-sm text-amber-400">
                        {{ t("onboarding.remoteDisable") }}
                    </p>
                    <template v-if="!wizardFormId || wantsRemote">
                        <p v-if="wizardFormId && mode !== 'external'" class="text-sm text-muted">{{ t("onboarding.remoteGuide") }}</p>
                        <label class="field-label">{{ t(wizardFormId ? "onboarding.remoteMethod" : "remote.mode") }}
                            <select class="field-input mt-2" v-model="mode">
                                <option v-for="value in wizardFormId ? remoteModes : modes" :key="value" :value="value">{{ t(wizardFormId ? `onboarding.methods.${value}` : `remote.modes.${value}`) }}</option>
                            </select>
                        </label>
                        <p class="text-sm text-muted">{{ t(`remote.hints.${mode}`) }}</p>
                    </template>
                    <label v-if="mode === 'external'" class="field-label block">
                        {{ t("remote.publicUrl") }}
                        <input class="field-input mt-1" name="public-url" inputmode="url" autocomplete="off"
                            maxlength="512" v-model.trim="draft.public_url" placeholder="https://media.example.org"
                            :required="draft.discovery_enabled" :aria-invalid="invalidAddress" />
                        <span class="mt-1 block text-sm" :class="invalidAddress ? 'text-amber-400' : 'text-muted'">
                            {{ t(invalidAddress ? (draft.public_url ? "remote.invalidUrl" : "remote.missingUrl") : "remote.publicUrlHelp") }}
                        </span>
                    </label>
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
                    <label class="flex items-start gap-3">
                        <input type="checkbox" class="mt-1 accent-primary-500" name="discovery" v-model="draft.discovery_enabled" />
                        <span>{{ t("remote.discovery") }}
                            <span class="block text-sm text-muted">{{ t("remote.discoveryHelp") }}</span>
                        </span>
                    </label>
                    <details v-if="draft.discovery_enabled && !wantsRemote" class="text-sm text-muted">
                        <summary class="cursor-pointer">{{ t("remote.advanced") }}</summary>
                        <label class="field-label mt-3 block">
                            {{ t("remote.lanPort") }}
                            <input class="field-input mt-1" type="number" min="1" max="65535" required v-model.number="draft.lan_port" />
                        </label>
                    </details>
                </div>
                <aside v-if="(wizardFormId || wantsRemote) && (complete || mode !== 'external' || !serverUrl)" class="space-y-2 rounded-lg bg-primary-600/10 p-4 text-sm">
                    <h4 class="font-semibold">{{ t("remote.serverAddress.title") }}</h4>
                    <p v-if="!wantsRemote">{{ t(address ? "remote.serverAddress.current" : "remote.serverAddress.local") }}</p>
                    <p v-else-if="mode === 'external' && !serverUrl">{{ t(address ? "remote.serverAddress.proxy" : "remote.serverAddress.external") }}</p>
                    <p v-else-if="previewing" aria-live="polite">
                        {{ t(previewIp === undefined ? "remote.serverAddress.detecting" : previewIp ? "remote.serverAddress.preview" : "remote.serverAddress.after") }}
                    </p>
                    <p v-else-if="serverUrl">{{ t("remote.serverAddress.enter") }}</p>
                    <p v-else-if="mode === 'ip' && draft.automatic">
                        {{ t("remote.serverAddress.pending") }}
                    </p>
                    <p v-else>{{ t(mode === "ip" ? "remote.serverAddress.ip" : "remote.serverAddress.domain") }}</p>
                    <CopyAddress v-if="(complete || previewing) && address" :key="address" :address="address" />
                    <code v-else-if="serverUrl" class="block select-all break-all text-base text-primary-300">{{ serverUrl }}</code>
                    <p v-if="native && !complete" class="text-muted">{{ t("remote.serverAddress.port", { port: draft.tls_port }) }}</p>
                </aside>
                <p v-if="status.cleanup_failed" role="alert" class="text-amber-400">{{ t("remote.cleanup") }}</p>
                <div v-if="showStatus" class="rounded-md bg-black/20 p-3 text-sm space-y-1" role="status">
                    <p><template v-if="!complete">{{ t("remote.status") }} · </template>{{ t(`remote.${status.state}`) }} {{ status.protocol }}</p>
                    <template v-if="saved.config.enabled && saved.config.mode !== 'external'">
                        <p v-if="status.expires">{{ t("remote.expires", { date: new Date(status.expires).toLocaleString(locale) }) }}</p>
                        <p v-if="status.local">{{ t("remote.gatewayLabel") }} {{ status.gateway }} · TCP {{ status.external || 'WAN' }}:{{ saved.config.public_port }} → {{ status.local }}:{{ saved.config.mode === "proxy" ? saved.config.proxy_port : saved.config.tls_port }}</p>
                        <p v-if="serverUrl">{{ t("remote.external") }}</p>
                    </template>
                </div>
                <div v-if="showStatus" class="flex flex-wrap gap-3">
                    <button v-if="!wizardFormId" class="rounded-md bg-primary-600 px-4 py-2 text-white disabled:opacity-50" :disabled="!changed" type="submit">{{ t("common.save") }}</button>
                    <button v-if="saved.config.enabled && saved.config.mode !== 'external'" class="rounded-md border border-gray-600 px-4 py-2 disabled:opacity-50" type="button" :disabled="changed || !saved.config.enabled" @click="update('test')">{{ t("remote.test") }}</button>
                </div>
            </fieldset>
        </form>
    </section>
</template>
