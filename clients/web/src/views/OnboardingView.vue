<script setup lang="ts">
import { nextTick, ref, useId } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { type Library, libraries } from "@/api/client";
import AdminIcon from "@/components/AdminIcon.vue";
import DetectedGpu from "@/components/DetectedGpu.vue";
import LibraryForm from "@/components/LibraryForm.vue";
import RemoteAccess from "@/components/RemoteAccess.vue";
import StorageOverview from "@/components/StorageOverview.vue";

const { t } = useI18n();
const router = useRouter();
const stages = ["hardware", "libraries", "remote"] as const;
const step = ref(0);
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

async function move(to: number) {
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
    <main id="main-content" class="auth-layout min-h-dvh px-5 py-8 sm:py-12">
        <div class="mx-auto max-w-3xl space-y-6">
            <header class="flex items-center justify-between gap-4">
                <img src="/assets/brand/ferelix-wordmark.svg" alt="Ferelix" width="146" height="46" />
                <button v-if="!complete" type="button" class="text-sm text-muted hover:text-white" :disabled="step === 2 && remoteBusy" @click="router.replace('/')">{{ t("onboarding.skip") }}</button>
            </header>
            <ol v-if="!complete" class="grid grid-cols-3 gap-2 text-xs sm:gap-3 sm:text-sm">
                <li v-for="(stage, index) in stages" :key="stage" :aria-current="index === step ? 'step' : undefined"
                    class="border-t-2 pt-3" :class="index <= step ? 'border-primary-400 text-primary-300' : 'border-outline text-muted'">
                    <span class="hidden sm:inline">{{ index + 1 }} · </span>{{ t(`onboarding.${stage}`) }}
                </li>
            </ol>
            <div aria-live="polite">
                <h1 ref="title" tabindex="-1" class="outline-none text-3xl font-semibold tracking-tight">{{ t(complete ? "onboarding.completeTitle" : `onboarding.${stages[step]}Title`) }}</h1>
                <p v-if="!complete" class="mt-2 leading-6 text-muted">{{ t(`onboarding.${stages[step]}Help`) }}</p>
            </div>
            <div v-show="step === 0" class="space-y-4">
                <DetectedGpu />
                <StorageOverview />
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
            <footer v-if="complete" class="flex flex-col-reverse gap-3 sm:flex-row sm:justify-between">
                <button type="button" class="button-secondary" @click="showConfirmation(false)">{{ t("onboarding.editRemote") }}</button>
                <button type="button" class="button-primary" @click="router.replace('/')">{{ t("onboarding.home") }}</button>
            </footer>
            <footer v-else class="flex items-center justify-between gap-4">
                <button v-if="step" class="button-secondary" type="button" :disabled="step === 2 && remoteBusy" @click="move(step - 1)">{{ t("common.back") }}</button>
                <button v-if="step === 2" type="submit" :form="remoteFormId" class="button-primary ml-auto" :disabled="remoteBusy">
                    {{ t("onboarding.finish") }}
                </button>
                <button v-else type="button" class="button-primary ml-auto" @click="move(step + 1)">{{ t("common.next") }}</button>
            </footer>
        </div>
    </main>
</template>
