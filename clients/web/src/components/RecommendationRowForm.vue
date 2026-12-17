<script setup lang="ts">
import { computed, onMounted, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import type { CatalogueFilters as Filters, HomepageRow, RecommendationRowCreate } from "@/api/client";
import { type ItemCard, items, libraries as libraryApi, recommendationRows as rowApi } from "@/api/client";
import CatalogueSort from "@/components/CatalogueSort.vue";
import CatalogueFilters from "./CatalogueFilters.vue";
import ModalDialog from "./ModalDialog.vue";
import PosterImage from "./PosterImage.vue";

const modalFormId = useId();

const props = defineProps({
    source: { type: Object, default: null },
    row: {
        type: Object,
        default: null,
    },
    libraryId: {
        type: Number,
        default: null,
    },
});

const emit = defineEmits(["close", "saved"]);

const { t } = useI18n();

const libraries = ref([]);
const loading = ref(false);
const error = ref("");
const filterCriteriaError = ref("");

type RowForm = RecommendationRowCreate & {
    filter_criteria: { catalogue?: Filters; sort?: NonNullable<HomepageRow["browse"]>["sort"]; limit?: number };
};
const form = ref<RowForm>({
    library_id: null,
    name: "",
    filter_criteria: {
        order_by: "scanned_at",
        order: "DESC",
        limit: 20,
    },
    visible_on_homepage: false,
    visible_on_recommend: false,
});

const filterCriteriaJson = computed({
    get() {
        try {
            return JSON.stringify(form.value.filter_criteria, null, 2);
        } catch {
            return "{}";
        }
    },
    set(value) {
        try {
            const parsed = JSON.parse(value);
            if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error();
            form.value.filter_criteria = parsed;
            filterCriteriaError.value = "";
        } catch (e) {
            filterCriteriaError.value = t("recommendationRows.invalidJson");
        }
    },
});

const selectedLibrary = computed(() => libraries.value.find((lib) => lib.id === form.value.library_id));
const previewDisplayName = computed(() => {
    if (!form.value.name) return "";

    const libraryName = selectedLibrary.value?.name || "Library Name";

    // If name contains %LIBRARY_NAME%, replace it; otherwise use name as-is
    // Also support backward compatibility with {library_name}
    let displayName = form.value.name;
    if (displayName.includes("%LIBRARY_NAME%")) {
        displayName = displayName.replace("%LIBRARY_NAME%", libraryName);
    } else if (displayName.includes("{library_name}")) {
        displayName = displayName.replace("{library_name}", libraryName);
    }

    return displayName;
});

// Watch for filter criteria changes to validate
watch(
    () => form.value.filter_criteria,
    () => {
        filterCriteriaError.value = "";
    },
    { deep: true },
);

async function loadLibraries() {
    try {
        libraries.value = await libraryApi.getAllLibraries();
    } catch (err) {
        console.error("Failed to load libraries:", err);
        error.value = err.data?.detail || t("libraries.loadFailed");
    }
}

function initializeForm() {
    const source = props.row ?? props.source;
    if (source) {
        form.value = {
            library_id: source.library_id,
            name: props.source ? t("admin.copy", { name: source.name }) : source.name,
            filter_criteria: source.is_special
                ? { catalogue: {}, sort: "added", limit: source.filter_criteria.limit ?? 20 }
                : JSON.parse(JSON.stringify(source.filter_criteria)),
            visible_on_homepage: source.visible_on_homepage,
            visible_on_recommend: source.visible_on_recommend,
        };
    } else {
        form.value = {
            library_id: props.libraryId || null,
            name: "",
            filter_criteria: { catalogue: {}, sort: "added", limit: 20 },
            visible_on_homepage: false,
            visible_on_recommend: true,
        };
    }
}

function updateLimit(event: Event) {
    const input = event.currentTarget as HTMLInputElement;
    if (!input.value) {
        form.value.filter_criteria.limit = undefined;
        return;
    }
    const limit = Math.max(1, Math.min(100, Math.trunc(input.valueAsNumber)));
    // Vue won't patch the input if the clamped value is already in the model.
    if (input.value !== String(limit)) input.value = String(limit);
    form.value.filter_criteria.limit = limit;
}

const invalidLimit = computed(() => {
    const { catalogue, limit } = form.value.filter_criteria;
    return !!catalogue && !props.row?.is_special && (!Number.isInteger(limit) || limit < 1 || limit > 100);
});

async function handleSubmit() {
    if (filterCriteriaError.value || invalidLimit.value) {
        return;
    }

    loading.value = true;
    error.value = "";

    try {
        const data = {
            library_id: form.value.library_id,
            name: form.value.name,
            filter_criteria: form.value.filter_criteria,
            visible_on_homepage: form.value.visible_on_homepage,
            visible_on_recommend: form.value.visible_on_recommend,
        };

        if (props.row) {
            const updateData = { ...data };
            if (props.row.is_special) {
                delete updateData.library_id;
                delete updateData.filter_criteria;
            } else {
                delete updateData.library_id;
            }
            await rowApi.updateRow(props.row.id, updateData);
        } else {
            // If libraryId prop is provided, use the library-specific endpoint
            if (props.libraryId) {
                await rowApi.addLibraryRow(Number(props.libraryId), data);
            } else {
                await rowApi.createRow(data);
            }
        }

        emit("saved");
    } catch (err) {
        console.error("Failed to save recommendation row:", err);
        error.value = err.data?.detail || t("recommendationRows.saveFailed");
    } finally {
        loading.value = false;
    }
}

const preview = ref<ItemCard[]>([]);
const previewRetry = ref(0);
let previewKey = "";
const previewStatus = ref<"loading" | "ready" | "failed">("loading");
watch(
    () => [form.value.library_id, form.value.filter_criteria, previewRetry.value] as const,
    ([id, criteria], _, cleanup) => {
        if (invalidLimit.value) return;
        // Preserve the last results only when reordering the same selection.
        const key = JSON.stringify([id, criteria.catalogue, criteria.limit]);
        if (key !== previewKey) preview.value = [];
        previewKey = key;
        previewStatus.value = "loading";
        if (!id || !criteria.catalogue) return;
        const controller = new AbortController();
        const body = {
            catalogue: { ...criteria.catalogue, available_titles: true },
            sort: criteria.sort ?? "title",
            limit: criteria.limit ?? 20,
        };
        async function loadPreview(retry = true) {
            try {
                const data = await rowApi.preview(id, body, controller.signal);
                if (controller.signal.aborted) return;
                preview.value = data;
                previewStatus.value = "ready";
            } catch (error) {
                if (controller.signal.aborted) return;
                const status = (error as { status?: number } | null)?.status;
                if (retry && (error instanceof TypeError || (status && status >= 500))) {
                    timer = setTimeout(() => loadPreview(false), 1000);
                    return;
                }
                previewStatus.value = "failed";
            }
        }
        let timer = setTimeout(() => loadPreview(), 350);
        cleanup(() => {
            clearTimeout(timer);
            controller.abort();
        });
    },
    { deep: true },
);
onMounted(async () => {
    initializeForm();
    await loadLibraries();
});
</script>

<template>
    <ModalDialog
        :label="row ? $t('recommendationRows.edit') : $t('recommendationRows.add')"
        width="md"
        :busy="loading"
        @close="$emit('close')"
    >
        <form :id="modalFormId" @submit.prevent="handleSubmit">
            <div class="space-y-4">
                <p v-if="libraryId" class="text-sm text-muted">{{ selectedLibrary?.name }}</p>
                <div v-else>
                    <label for="row-library" class="field-label mb-2">
                        {{ $t("recommendationRows.library") }} <span class="text-red-400">*</span>
                    </label>
                    <select
                        id="row-library"
                        v-model="form.library_id"
                        required
                        :disabled="!!row || !!libraryId"
                        class="w-full px-3 py-2 bg-surface-raised text-white rounded-md disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                        <option value="">{{ $t("common.select") }}</option>
                        <option v-for="lib in libraries" :key="lib.id" :value="lib.id">
                            {{ lib.name }}
                        </option>
                    </select>
                </div>

                <!-- Name -->
                <div>
                    <label for="row-name" class="field-label mb-2">
                        {{ $t("recommendationRows.name") }} <span class="text-red-400">*</span>
                    </label>
                    <input
                        id="row-name"
                        v-model="form.name"
                        type="text"
                        required
                        class="field-input"
                        :placeholder="$t('recommendationRows.namePlaceholder')"
                    />
                </div>

                <div
                    v-if="form.filter_criteria.catalogue && !row?.is_special"
                    class="space-y-4 border-t border-outline pt-4"
                >
                    <h3 class="font-semibold">{{ t("admin.filters") }}</h3>
                    <CatalogueFilters
                        v-if="selectedLibrary"
                        v-model="form.filter_criteria.catalogue"
                        :initial-rule="!row && !source"
                        :library-id="form.library_id"
                        :kind="selectedLibrary.library_type === 'movie' ? 'movie' : 'series'"
                    />
                    <div class="flex flex-wrap items-center justify-between gap-3">
                        <CatalogueSort v-model="form.filter_criteria.sort" />
                        <label class="flex items-center gap-3 text-sm text-muted">
                            {{ $t("filters.limit") }}
                            <input
                                :value="form.filter_criteria.limit"
                                @input="updateLimit"
                                class="field-input w-20 px-2 py-2 text-sm"
                                type="number"
                                min="1"
                                max="100"
                                step="1"
                                :aria-invalid="invalidLimit"
                                :aria-describedby="invalidLimit ? modalFormId + '-limit-error' : undefined"
                                required
                            />
                        </label>
                        <p v-if="invalidLimit" :id="modalFormId + '-limit-error'" role="alert" class="text-xs text-red-300 basis-full text-right">
                            {{ t("admin.invalidLimit") }}
                        </p>
                    </div>
                </div>
                <div v-else-if="!row?.is_special">
                    <label for="row-filterCriteria" class="field-label mb-2">
                        {{ $t("recommendationRows.filterCriteria") }} <span class="text-red-400">*</span>
                    </label>
                    <textarea
                        id="row-filterCriteria"
                        v-model="filterCriteriaJson"
                        :disabled="row?.is_special"
                        rows="6"
                        class="w-full px-3 py-2 bg-surface-raised text-white rounded-md font-mono text-sm disabled:opacity-50 disabled:cursor-not-allowed"
                        :placeholder="$t('recommendationRows.filterCriteriaPlaceholder')"
                    ></textarea>
                    <p v-if="row?.is_special" class="mt-1 text-xs text-yellow-400">
                        {{ $t("recommendationRows.filterCriteriaCannotChange") }}
                    </p>
                    <p v-else class="mt-1 text-xs text-gray-400">
                        {{ $t("recommendationRows.filterCriteriaHelp") }}
                    </p>
                    <div v-if="filterCriteriaError" class="mt-2 text-red-400 text-sm">
                        {{ filterCriteriaError }}
                    </div>
                </div>

                <section class="space-y-3 border-t border-outline pt-4">
                    <h3 class="font-semibold">{{ t("admin.visibility") }}</h3>
                    <div class="flex flex-wrap gap-x-8 gap-y-3">
                        <label class="flex cursor-pointer items-center gap-2 text-sm">
                            <input v-model="form.visible_on_homepage" type="checkbox" class="visibility-check" />
                            {{ t("common.homepage") }}
                        </label>
                        <label class="flex cursor-pointer items-center gap-2 text-sm">
                            <input v-model="form.visible_on_recommend" type="checkbox" class="visibility-check" />
                            {{ t("admin.recommend") }}
                        </label>
                    </div>
                </section>
                <section v-if="form.filter_criteria.catalogue && form.library_id && (!invalidLimit || preview.length)" class="rounded-xl bg-background p-4">
                    <h3 class="mb-2 truncate text-sm font-medium">{{ previewDisplayName || t("admin.preview") }}</h3>
                    <div v-if="preview.length" class="grid grid-cols-5 gap-2">
                        <div v-for="card in preview" :key="card.id" class="min-w-0">
                            <div class="aspect-2/3 overflow-hidden rounded-md">
                                <PosterImage :src="items.artworkUrl(card.poster_url)" />
                            </div>
                            <p class="mt-1 truncate text-xs text-muted" :title="card.title">{{ card.title }}</p>
                        </div>
                    </div>
                    <p v-if="!invalidLimit && previewStatus === 'failed'" role="alert" class="mt-2 flex items-center gap-3 text-xs text-muted">
                        {{ t(preview.length ? "admin.previewStale" : "admin.previewFailed") }}
                        <button type="button" class="text-primary-300 hover:underline" @click="previewRetry++">{{ t("common.retry") }}</button>
                    </p>
                    <p v-else-if="!invalidLimit && !preview.length" role="status" class="text-xs text-muted">
                        {{ t(previewStatus === "loading" ? "common.loading" : "admin.noTitles") }}
                    </p>
                </section>
                <!-- Special Row Info -->
                <div v-if="row?.is_special" class="bg-yellow-900/20 border border-yellow-700 rounded-md p-3">
                    <p class="text-sm text-yellow-300">
                        {{ $t("recommendationRows.specialRowInfo") }}
                    </p>
                </div>
            </div>

            <!-- Error message -->
            <div v-if="error" class="mt-4 text-red-400 text-sm">
                {{ error }}
            </div>
        </form>
        <template #footer>
            <button type="button" @click="$emit('close')" class="button-secondary">
                {{ $t("common.cancel") }}
            </button>
            <button
                type="submit"
                :form="modalFormId"
                :disabled="loading || invalidLimit || !!filterCriteriaError || (form.filter_criteria.catalogue && !form.name.trim())"
                class="button-primary"
            >
                {{ loading ? $t("common.loading") : $t("common.save") }}
            </button>
        </template>
    </ModalDialog>
</template>

<style scoped>
.visibility-check {
    width: 1.25rem;
    height: 1.25rem;
    accent-color: var(--color-primary-500);
}
@media (forced-colors: none) {
    .visibility-check {
        appearance: none;
        border: 1px solid var(--color-muted);
        border-radius: var(--ui-radius);
        background-color: var(--color-background);
        transition: background-color 120ms, border-color 120ms;
    }
    label:hover .visibility-check {
        border-color: var(--color-primary-300);
    }
    .visibility-check:checked {
        border-color: var(--color-primary-500);
        background: var(--color-primary-500) center / 16px no-repeat url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath d='M3 8l3.5 3.5L13 5' fill='none' stroke='white' stroke-linecap='round' stroke-linejoin='round' stroke-width='2.5'/%3E%3C/svg%3E");
    }
}
</style>
