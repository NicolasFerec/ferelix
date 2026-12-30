<script setup lang="ts">
import { computed, nextTick, onMounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type Library, type LibraryCreate, libraries as libraryApi, settings } from "@/api/client";
import AdminIcon from "./AdminIcon.vue";
import DirectoryBrowser from "./DirectoryBrowser.vue";
import DropdownSelect from "./DropdownSelect.vue";
import ModalDialog from "./ModalDialog.vue";

const props = defineProps<{ library?: Library | null; preset?: "movie" | "tv_show" }>();
const emit = defineEmits<{ close: []; saved: [library: Library] }>();
const { t, locale } = useI18n();
const modalFormId = useId();
const monitoringAvailable = ref(false);
const loading = ref(false);
const error = ref("");
const browsing = ref<number | null>(null);
const paths = ref<string[]>([]);
const expanded = ref(false);
const customLocale = ref(false);
const metadataPanel = ref<HTMLElement>();
const errorBox = ref<HTMLElement>();
const icons = [null, "movie", "tv_show", "star", "music", "users", "folder", "globe", "heart"] as const;
const types = ["movie", "tv_show"] as const;
const regions = "fr-FR fr-CA fr-BE fr-CH en-US en-GB en-CA en-AU de-DE es-ES es-MX it-IT nl-NL pt-BR pt-PT ja-JP ko-KR zh-CN zh-TW pl-PL ru-RU sv-SE da-DK fi-FI hi-IN tr-TR".split(" ");
const schedules = [0, 1, 7, 30, 90, -1] as const;

function initialForm(library?: Library | null): LibraryCreate {
    return {
        name: library?.name ?? (props.preset ? t(`libraries.type.${props.preset}`) : ""),
        icon: library?.icon ?? null,
        library_type: library?.library_type === "show" ? "tv_show" : library?.library_type ?? props.preset ?? "movie",
        enabled: library?.enabled ?? true,
        watch_enabled: library?.watch_enabled ?? true,
        detect_intros: library?.detect_intros ?? null,
        detect_credits: library?.detect_credits ?? null,
        metadata_locale: library?.metadata_locale ?? (props.preset && locale.value.startsWith("en") ? "en-US" : "fr-FR"),
        metadata_refresh_days: library?.metadata_refresh_days ?? 0,
        metadata_export_nfo: library?.metadata_export_nfo ?? false,
    };
}
const form = ref(initialForm());
watch(() => props.library, library => {
    form.value = initialForm(library);
    paths.value = library ? [...(library.paths ?? [library.path])] : [];
    expanded.value = false;
    customLocale.value = false;
    browsing.value = null;
    error.value = "";
}, { immediate: true });

onMounted(async () => {
    try {
        monitoringAvailable.value = (await settings.getSettings()).library_watch_enabled;
    } catch {
        // Never overwrite the library preference if the server setting is unavailable.
        monitoringAvailable.value = false;
    }
});

const languages = computed(() => {
    const names = new Intl.DisplayNames(locale.value, { type: "language", languageDisplay: "standard" });
    const codes = new Set([...regions, props.library?.metadata_locale || "fr-FR"]);
    return [...codes].map(code => {
        let name = code;
        try { name = names.of(code) || code; } catch { /* Preserve legacy codes. */ }
        return { code, name: name.charAt(0).toLocaleUpperCase(locale.value) + name.slice(1) };
    }).sort((a,b) => a.name.localeCompare(b.name, locale.value));
});
const localeOptions = computed(() => [
    ...languages.value.map(({ code, name }) => ({ value: code, label: name, flag: code.split("-")[1] })),
    { value: "", label: t("libraries.otherLocale") },
]);
const selectedLocale = computed({
    get: () => customLocale.value ? "" : form.value.metadata_locale,
    set: (code: string) => {
        customLocale.value = !code;
        if (code) form.value.metadata_locale = code;
    },
});
function frequency(days: number) {
    if (days === 0) return t("metadata.adaptive");
    if (days === -1) return t("metadata.manualOnly");
    return t("metadata.intervalDays", days);
}
const summary = computed(() => [
    languages.value.find(entry => entry.code === form.value.metadata_locale)?.name ?? form.value.metadata_locale,
    form.value.metadata_refresh_days === 0 ? t("libraries.automaticRefresh") : frequency(form.value.metadata_refresh_days),
    ...(form.value.metadata_export_nfo ? ["NFO"] : []),
].join(" · "));

async function toggleMetadata() {
    if (expanded.value && customLocale.value) {
        const input = metadataPanel.value?.querySelector<HTMLInputElement>("#locale-code");
        if (input && !input.reportValidity()) return;
    }
    expanded.value = !expanded.value;
    await nextTick();
    if (expanded.value) metadataPanel.value?.scrollIntoView?.({ block: "nearest" });
}
function fail(message: string) {
    error.value = t(message);
    nextTick(() => errorBox.value?.scrollIntoView?.({ block: "nearest" }));
}
function handlePathSelect(value: string) {
    const index = browsing.value;
    browsing.value = null;
    if (index === null) return;
    const path = value.trim();
    if (!path) return fail("libraries.pathRequired");
    const prefix = (folder: string) => folder.replace(/\/+$/, "") + "/";
    if (paths.value.some((other, i) => i !== index &&
        (prefix(other).startsWith(prefix(path)) || prefix(path).startsWith(prefix(other))))) {
        return fail("libraries.pathOverlap");
    }
    paths.value[index] = path;
    error.value = "";
}
async function handleSubmit() {
    if (loading.value) return;
    if (!form.value.name.trim()) return fail("libraries.nameRequired");
    if (!paths.value.length) return fail("libraries.pathRequired");
    loading.value = true;
    error.value = "";
    try {
        const payload = { ...form.value, name: form.value.name.trim(), path: paths.value[0], paths: [...paths.value] };
        const saved = props.library?.id
            ? await libraryApi.updateLibrary(props.library.id, {
                ...payload, watch_enabled: monitoringAvailable.value ? payload.watch_enabled : undefined,
            })
            : await libraryApi.createLibrary(payload);
        emit("saved", saved);
    } catch (reason) {
        const status = reason instanceof Error && "status" in reason ? reason.status : null;
        fail(status === 409 ? "libraries.pathTaken" : status === 422 ? "libraries.pathOverlap" :
            props.library ? "libraries.updateFailed" : "libraries.createFailed");
    } finally {
        loading.value = false;
    }
}
</script>

<template>
    <ModalDialog :label="t(library ? 'libraries.edit' : 'libraries.newTitle')" width="md" :busy="loading" @close="emit('close')">
        <form :id="modalFormId" class="library-editor text-sm" @submit.prevent="handleSubmit">
            <fieldset :disabled="loading" class="min-w-0">
                <div class="grid gap-4 sm:grid-cols-2">
                    <label class="field-label">
                        {{ t("libraries.libraryName") }}
                        <input id="library-name" v-model="form.name" required class="field-input" :placeholder="t('libraries.namePlaceholder')" />
                    </label>
                    <fieldset class="min-w-0">
                        <legend class="field-label">{{ t("libraries.contentType") }}</legend>
                        <div class="mt-2 grid h-[42px] grid-cols-2 gap-1 rounded-lg border border-outline bg-background p-[3px]">
                            <label v-for="type in types" :key="type" class="relative">
                                <input v-model="form.library_type" type="radio" name="library-type" :value="type" class="peer sr-only" />
                                <span class="flex h-full cursor-pointer items-center justify-center gap-2 rounded-md text-muted hover:text-white peer-checked:bg-primary-500/20 peer-checked:text-primary-300 peer-checked:ring-1 peer-checked:ring-inset peer-checked:ring-primary-400/40 peer-focus-visible:outline-2 peer-focus-visible:outline-primary-400">
                                    <AdminIcon :name="type" class="size-[18px]" />{{ t('libraries.type.' + type) }}
                                </span>
                            </label>
                        </div>
                    </fieldset>
                </div>

                <fieldset class="mt-4">
                    <legend class="field-label">{{ t("libraries.tvIcon") }}</legend>
                    <div class="mt-2 flex flex-wrap gap-2">
                        <label v-for="icon in icons" :key="icon ?? 'auto'" class="relative" :title="t(`libraries.icons.${icon ?? 'auto'}`)">
                            <input v-model="form.icon" type="radio" name="library-icon" :value="icon" class="peer sr-only"
                                :aria-label="t(`libraries.icons.${icon ?? 'auto'}`)" />
                            <span class="flex h-10 min-w-10 cursor-pointer items-center justify-center gap-2 rounded-lg border border-outline px-2 text-muted hover:text-white peer-checked:border-primary-400 peer-checked:bg-primary-500/20 peer-checked:text-primary-300 peer-focus-visible:outline-2 peer-focus-visible:outline-primary-400">
                                <AdminIcon :name="icon ?? (form.library_type === 'movie' ? 'movie' : 'tv_show')" class="size-5" />
                                <template v-if="!icon">{{ t("libraries.icons.auto") }}</template>
                            </span>
                        </label>
                    </div>
                </fieldset>

                <div class="mt-5 mb-2 flex items-center justify-between">
                    <h3 class="field-label">{{ t("libraries.folders") }}</h3>
                    <button v-if="paths.length" type="button" class="flex items-center gap-1.5 py-1 font-medium text-primary-400 hover:text-primary-300" @click="browsing = paths.length">
                        <AdminIcon name="plus" class="size-4" />{{ t("libraries.addFolder") }}
                    </button>
                </div>
                <button v-if="!paths.length" type="button" class="flex min-h-14 w-full items-center justify-center gap-2 rounded-lg border border-dashed border-outline bg-background/60 text-muted hover:border-primary-400 hover:text-white" @click="browsing = 0">
                    <AdminIcon name="folder" class="size-5" />{{ t("libraries.chooseFolder") }}
                </button>
                <ul v-else class="space-y-2">
                    <li v-for="(path, index) in paths" :key="path" class="flex min-h-[50px] items-center gap-1 rounded-lg border border-outline bg-background/70 pr-2 pl-3 text-muted">
                        <AdminIcon name="folder" class="mr-2 size-[18px]" />
                        <span dir="rtl" class="min-w-0 flex-1 truncate text-left text-foreground" :title="path"><bdi dir="ltr">{{ path }}</bdi></span>
                        <button type="button" class="folder-action" :aria-label="t('libraries.editFolder', { number: index + 1 })" :title="t('libraries.editFolder', { number: index + 1 })" @click="browsing = index">
                            <AdminIcon name="edit" class="size-4" />
                        </button>
                        <button type="button" class="folder-action hover:text-red-400" :aria-label="t('libraries.removeFolder', { number: index + 1 })" :title="t('libraries.removeFolder', { number: index + 1 })" @click="paths.splice(index, 1); error = ''">
                            <AdminIcon name="plus" class="size-[18px] rotate-45" />
                        </button>
                    </li>
                </ul>

                <label v-if="monitoringAvailable" class="mt-1 flex cursor-pointer items-center gap-3 py-5">
                    <AdminIcon name="activity" class="hidden size-5 text-muted sm:block" />
                    <span class="flex-1 font-medium">{{ t("libraries.monitoring") }}
                        <span id="watch-hint" class="mt-1 block text-xs font-normal text-muted">{{ t("libraries.monitoringHint") }}</span>
                    </span>
                    <input id="watch-enabled" v-model="form.watch_enabled" type="checkbox" :aria-checked="form.watch_enabled" role="switch" class="admin-switch" aria-describedby="watch-hint" />
                </label>

                <section class="border-t border-outline py-5" :class="{ 'mt-5': !monitoringAvailable }">
                    <h3 class="flex items-center gap-3 font-medium">
                        <AdminIcon name="segments" class="hidden size-5 text-muted sm:block" />
                        {{ t("admin.segments") }}
                    </h3>
                    <p class="mt-1 text-xs text-muted sm:ml-8">{{ t("segments.overrideHint") }}</p>
                    <div class="mt-3 grid gap-3 sm:grid-cols-2 sm:ml-8">
                        <label v-for="key in (form.library_type === 'movie' ? ['detect_credits'] as const : ['detect_intros', 'detect_credits'] as const)"
                            :key="key" class="field-label">
                            {{ t(key === 'detect_intros' ? 'segments.intro' : 'segments.credits') }}
                            <select :id="key" v-model="form[key]" class="field-input">
                                <option :value="null">{{ t("segments.inherit") }}</option>
                                <option :value="true">{{ t("segments.on") }}</option>
                                <option :value="false">{{ t("segments.off") }}</option>
                            </select>
                        </label>
                    </div>
                </section>

                <section ref="metadataPanel" class="scroll-mb-5 border-t border-outline">
                    <button type="button" class="flex w-full items-center gap-3 pt-5 text-left hover:text-primary-300" :aria-expanded="expanded" aria-controls="library-metadata" @click="toggleMetadata">
                        <AdminIcon name="settings" class="hidden size-5 text-muted sm:block" />
                        <span class="min-w-0 flex-1 font-medium">{{ t("libraries.metadataTitle") }}
                            <span v-if="!expanded" class="mt-1 block text-xs font-normal text-muted">{{ summary }}</span>
                        </span>
                        <AdminIcon :name="expanded ? 'up' : 'down'" class="size-4 text-muted" />
                    </button>
                    <div v-show="expanded" id="library-metadata" class="mt-4 grid gap-4 sm:grid-cols-2">
                        <div class="min-w-0">
                            <label for="metadata-locale" class="field-label" :title="t('metadata.localeHelp')">{{ t("libraries.languageRegion") }}</label>
                            <DropdownSelect id="metadata-locale" field :options="localeOptions" :model-value="selectedLocale"
                                :disabled="loading" @update:model-value="selectedLocale = String($event)" />
                        </div>
                        <label v-if="customLocale" class="field-label">{{ t("metadata.locale") }}
                            <input id="locale-code" v-model="form.metadata_locale" class="field-input" required pattern="[a-z]{2,3}(-[A-Z]{2})?" placeholder="fr-FR" />
                            <span class="mt-1 block text-xs text-muted">{{ t("metadata.localeHelp") }}</span>
                        </label>
                        <label class="field-label">{{ t("metadata.refreshSchedule") }}
                            <select id="metadata-refresh" v-model.number="form.metadata_refresh_days" class="field-input" :title="t(form.metadata_refresh_days === 0 ? 'metadata.adaptiveHelp' : 'metadata.refreshHelp')">
                                <option v-for="days in schedules" :key="days" :value="days">{{ frequency(days) }}</option>
                            </select>
                        </label>
                        <label class="flex items-center gap-2.5 sm:col-span-2">
                            <input id="export-nfo" v-model="form.metadata_export_nfo" type="checkbox" class="size-4 shrink-0 accent-primary-500" />
                            {{ t("metadata.exportNfo") }}
                        </label>
                    </div>
                </section>
                <p v-if="error" ref="errorBox" role="alert" class="form-error mt-4">{{ error }}</p>
            </fieldset>
        </form>
        <template #footer>
            <label class="mr-auto flex cursor-pointer items-center gap-2 text-sm font-medium">
                <input id="enabled" v-model="form.enabled" type="checkbox" :aria-checked="form.enabled" role="switch" class="admin-switch" :disabled="loading" />
                {{ t("libraries.enabled") }}
            </label>
            <button type="button" class="px-1 text-sm font-medium hover:text-white sm:px-3" :disabled="loading" @click="emit('close')">{{ t("common.cancel") }}</button>
            <button type="submit" :form="modalFormId" :disabled="loading" class="button-primary min-h-10 px-3 py-2 sm:px-4">
                {{ t(loading ? 'common.loading' : library ? 'common.save' : 'libraries.createButton') }}
            </button>
        </template>
    </ModalDialog>
    <DirectoryBrowser v-if="browsing !== null" :initial-path="paths[browsing] ?? ''" @close="browsing = null" @select="handlePathSelect" />
</template>

<style scoped>
.library-editor :deep(.field-input) {
    display: block;
    margin-top: 8px;
    height: 42px;
    font-size: 14px;
    padding: 8px 12px;
}
.library-editor :deep(button.field-input) {
    display: flex;
}
.library-editor select.field-input {
    appearance: none;
    padding-right: 36px;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 20 20' fill='none' stroke='%23abb7c9' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 8 4 4 4-4'/%3E%3C/svg%3E");
    background-position: right 12px center;
    background-repeat: no-repeat;
    background-size: 16px;
}
.folder-action {
    display: grid;
    place-items: center;
    width: 32px;
    height: 32px;
    border-radius: var(--ui-radius);
}
.folder-action:hover {
    background: rgb(255 255 255 / 6%);
}
.folder-action:first-of-type:hover {
    color: white;
}
</style>
