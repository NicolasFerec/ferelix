<script setup lang="ts">
import { nextTick, onMounted, ref, useId } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { type Library, libraries } from "@/api/client";
import AdminIcon from "@/components/AdminIcon.vue";
import DetectedGpu from "@/components/DetectedGpu.vue";
import LibraryForm from "@/components/LibraryForm.vue";
import RemoteAccess from "@/components/RemoteAccess.vue";
import SetupFrame from "@/components/SetupFrame.vue";
import StorageOverview from "@/components/StorageOverview.vue";

const { t } = useI18n();
const router = useRouter();
const step = ref<1 | 2>(1);
const complete = ref(false);

const title = ref<HTMLElement>();
const preset = ref<"movie" | "tv_show">();
const items = ref<Pick<Library, "id" | "name" | "path">[]>([]);
const listFailed = ref(false);
const loading = ref(false);
const remoteFormId = useId();
const remoteBusy = ref(false);
const visitedRemote = ref(false);

function showConfirmation(value: boolean) {
    complete.value = value;
    void nextTick().then(() => title.value?.focus());
}

onMounted(() => move(1));

async function move(to: 1 | 2) {
    complete.value = false;
    step.value = to;
    void nextTick().then(() => title.value?.focus());
    if (to === 2) visitedRemote.value = true;
    if (to !== 1 || loading.value) return;
    loading.value = true;
    listFailed.value = false;
    try {
        items.value = await libraries.getAllLibraries();
    } catch {
        listFailed.value = true;
    } finally {
        loading.value = false;
    }
}
function saved(library: Library) {
    items.value.push(library);
    preset.value = undefined;
}
</script>

<template>
    <SetupFrame :step="complete ? 3 : step">
        <template #exit>
            <button v-if="!complete" type="button" class="text-sm text-muted hover:text-white" :disabled="step === 2 && remoteBusy" @click="router.replace('/')">{{ t("onboarding.skip") }}</button>
        </template>
        <div aria-live="polite">
            <h1 ref="title" tabindex="-1" class="outline-none text-3xl font-semibold tracking-tight">{{ t(complete ? "onboarding.completeTitle" : step === 1 ? "onboarding.librariesTitle" : "onboarding.remoteTitle") }}</h1>
            <p v-if="!complete" class="mt-2 leading-6 text-muted">{{ t(step === 1 ? "onboarding.librariesHelp" : "onboarding.remoteHelp") }}</p>
        </div>
        <section v-if="step === 1" class="space-y-4">
            <div class="grid gap-3 sm:grid-cols-2">
                <button v-for="kind in (['movie', 'tv_show'] as const)" :key="kind" type="button"
                    class="surface-panel flex items-center gap-4 p-5 text-left hover:border-primary-400" :disabled="loading" @click="preset = kind">
                    <AdminIcon :name="kind" class="size-7 text-primary-300" />
                    <span class="grow font-medium">{{ t(`libraries.type.${kind}`) }}</span>
                    <AdminIcon name="plus" class="size-5" />
                </button>
            </div>
            <p v-if="loading">{{ t("common.loading") }}</p>
            <p v-if="listFailed" class="text-amber-200">{{ t("libraries.loadFailed") }}</p>
            <ul class="divide-y divide-white/10">
                <li v-for="library in items" :key="library.id" class="flex items-center gap-3 py-3">
                    <AdminIcon name="check" class="size-5 text-emerald-300" />
                    <div class="min-w-0"><strong>{{ library.name }}</strong><p class="break-all text-sm text-muted">{{ library.path }}</p></div>
                </li>
            </ul>
            <LibraryForm v-if="preset" :preset="preset" @close="preset = undefined" @saved="saved" />
        </section>
        <div v-if="visitedRemote" v-show="step === 2">
            <RemoteAccess :wizard-form-id="remoteFormId" @busy="remoteBusy = $event" :complete="complete" @finished="showConfirmation(true)" />
        </div>
        <section v-if="complete" class="surface-panel space-y-4 p-5">
            <h2 class="text-xl font-semibold">{{ t("onboarding.libraries") }}</h2>
            <p v-if="listFailed" class="text-amber-200">{{ t("libraries.loadFailed") }}</p>
            <p v-else-if="loading">{{ t("common.loading") }}</p>
            <p v-else-if="!items.length" class="text-muted">{{ t("onboarding.noLibraries") }}</p>
            <ul v-else><li v-for="library in items" :key="library.id" class="break-words">✓ {{ library.name }}</li></ul>
            <button type="button" class="button-secondary" @click="move(1)">{{ t("libraries.add") }}</button>
        </section>
        <details v-show="complete" class="space-y-4">
            <summary class="cursor-pointer text-primary-300">{{ t("onboarding.hardwareTitle") }}</summary>
            <DetectedGpu />
            <StorageOverview />
        </details>
        <footer v-if="complete" class="flex flex-col-reverse gap-3 sm:flex-row sm:justify-between">
            <button type="button" class="button-secondary" @click="showConfirmation(false)">{{ t("onboarding.editRemote") }}</button>
            <button type="button" class="button-primary" @click="router.replace('/')">{{ t("onboarding.home") }}</button>
        </footer>
        <footer v-else class="flex items-center justify-between gap-4">
            <button v-if="step === 2" class="button-secondary" type="button" :disabled="remoteBusy" @click="move(1)">{{ t("common.back") }}</button>
            <button v-if="step === 2" type="submit" :form="remoteFormId" class="button-primary ml-auto" :disabled="remoteBusy">
                {{ t("onboarding.finish") }}
            </button>
            <button v-else type="button" class="button-primary ml-auto" @click="move(2)">{{ t(items.length || loading || listFailed ? "common.next" : "onboarding.later") }}</button>
        </footer>
    </SetupFrame>
</template>
