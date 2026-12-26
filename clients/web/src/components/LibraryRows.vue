<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import {
    type DashboardLibrary,
    type RecommendationRow,
    type RecommendationRowUpdate,
    recommendationRows as rowApi,
} from "@/api/client";
import { useToast } from "@/composables/useToast";
import AdminActions from "./AdminActions.vue";
import AdminIcon from "./AdminIcon.vue";
import RecommendationRowForm from "./RecommendationRowForm.vue";

const props = defineProps<{
    library: DashboardLibrary;
}>();

const { t } = useI18n();
const toast = useToast();

const rows = ref<RecommendationRow[]>([]);
const loadingRows = ref(false);
const updatingVisibility = ref<number | null>(null);
const showRowForm = ref(false);
const editingRow = ref<RecommendationRow | null>(null);

function getDisplayName(row: RecommendationRow) {
    if (row.name === "Recently Released in %LIBRARY_NAME%") {
        return t("recommendationRows.recentlyReleasedIn", { library_name: props.library.name });
    }
    // Replace %LIBRARY_NAME% placeholder with actual library name
    let displayName = row.name;
    if (displayName.includes("%LIBRARY_NAME%")) {
        displayName = displayName.replace("%LIBRARY_NAME%", props.library.name);
    } else if (displayName.includes("{library_name}")) {
        // Backward compatibility with old format
        displayName = displayName.replace("{library_name}", props.library.name);
    }

    // Handle special recommendation rows with internationalization
    // Check if it's a "Recently Added" row (name starts with "Recently Added")
    if (row.name.startsWith("Recently Added")) {
        // For special "Recently Added" rows, use i18n
        if (displayName.includes(props.library.name)) {
            return t("recommendationRows.recentlyAddedIn", { library_name: props.library.name });
        }
        return t("recommendationRows.recentlyAdded");
    }

    return displayName;
}

async function loadRecommendationRows() {
    loadingRows.value = true;
    failed.value = false;
    try {
        rows.value = await rowApi.getLibraryRows(props.library.id);
    } catch (err: unknown) {
        failed.value = true;
        console.error("Failed to load recommendation rows:", err);
        const apiErr = err as { data?: { detail?: string } };
        toast.error(apiErr.data?.detail || t("recommendationRows.loadFailed"));
    } finally {
        loadingRows.value = false;
    }
}

async function handleToggleVisibility(row: RecommendationRow, type: string, checked: boolean) {
    updatingVisibility.value = row.id ?? null;
    try {
        const updateData: RecommendationRowUpdate = {};
        if (type === "recommend") {
            updateData.visible_on_recommend = checked;
        } else {
            updateData.visible_on_homepage = checked;
        }

        await rowApi.updateLibraryRow(props.library.id, row.id, updateData);

        // Update local state
        if (type === "recommend") {
            row.visible_on_recommend = checked;
        } else {
            row.visible_on_homepage = checked;
        }
    } catch (err: unknown) {
        console.error("Failed to update visibility:", err);
        const apiErr = err as { data?: { detail?: string } };
        toast.error(apiErr.data?.detail || t("recommendationRows.updateFailed"));
    } finally {
        updatingVisibility.value = null;
    }
}

function handleAddRow() {
    editingRow.value = null;
    showRowForm.value = true;
}

function handleEditRow(row: RecommendationRow) {
    editingRow.value = row;
    showRowForm.value = true;
}

async function handleDeleteRow(row: RecommendationRow) {
    if (row.is_special) {
        toast.warn(t("recommendationRows.cannotDeleteSpecial"));
        return;
    }

    if (!confirm(t("recommendationRows.confirmDelete"))) {
        return;
    }

    try {
        await rowApi.removeLibraryRow(props.library.id, row.id);
        await loadRecommendationRows();
    } catch (err: unknown) {
        console.error("Failed to delete recommendation row:", err);
        const apiErr = err as { data?: { detail?: string } };
        toast.error(apiErr.data?.detail || t("recommendationRows.deleteFailed"));
    }
}

function handleRowSaved() {
    toast.success(editingRow.value ? t("recommendationRows.updateSuccess") : t("recommendationRows.createSuccess"));
    showRowForm.value = false;
    editingRow.value = null;
    loadRecommendationRows();
}

const failed = ref(false);
const drag = ref<number | null>(null);
const ordering = ref(false);
const duplicate = ref<RecommendationRow | null>(null);
function copy(row: RecommendationRow) {
    duplicate.value = row;
    handleAddRow();
}
async function move(from: number | null, to: number) {
    if (from == null || from === to || ordering.value || to < 0 || to >= rows.value.length) return;
    const next = [...rows.value];
    next.splice(to, 0, next.splice(from, 1)[0]);
    ordering.value = true;
    try {
        await rowApi.reorder(
            props.library.id,
            next.map((row) => row.id).filter((id): id is number => id != null),
        );
        rows.value = next;
    } catch {
        toast.error(t("recommendationRows.updateFailed"));
        await loadRecommendationRows();
    } finally {
        ordering.value = false;
    }
}
onMounted(loadRecommendationRows);
</script>
<template>
    <section class="mt-9">
        <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
                <h2 class="text-xl font-semibold">{{ t("dashboard.recommendationRows") }}</h2>
                <p class="mt-1 text-sm text-muted">{{ t("admin.recommendations", { name: library.name }) }}</p>
            </div>
            <button type="button" class="button-secondary" :disabled="ordering" @click="handleAddRow">
                <AdminIcon name="plus" class="size-4" />{{ t("recommendationRows.add") }}
            </button>
        </div>
        <div class="surface-panel divide-y divide-outline">
            <p v-if="loadingRows" class="p-5">{{ t("common.loading") }}</p>
            <button type="button" v-else-if="failed" class="button-secondary" @click="loadRecommendationRows">
                {{ t("common.retry") }}
            </button>
            <p v-else-if="!rows.length" class="p-5 text-muted">{{ t("recommendationRows.noRows") }}</p>
            <template v-else>
                <div class="row heading text-sm text-muted">
                    <span>{{ t("recommendationRows.name") }}</span
                    ><span>{{ t("common.homepage") }}</span
                    ><span>{{ t("admin.recommend") }}</span>
                </div>
                <fieldset
                    :aria-label="getDisplayName(row)"
                    v-for="(row, i) in rows"
                    :key="row.id"
                    class="row text-sm"
                    :class="{ 'opacity-50': drag === i }"
                    :draggable="!ordering"
                    @dragstart="drag = i"
                    @dragend="drag = null"
                    @dragover.prevent
                    @drop.prevent="move(drag, i)"
                >
                    <div class="flex min-w-0 items-center gap-3 font-medium">
                        <span class="cursor-grab text-lg text-muted" aria-hidden="true">⠿</span
                        ><span class="truncate" :title="getDisplayName(row)">{{ getDisplayName(row) }}</span>
                    </div>
                    <label
                        v-for="field in ['visible_on_homepage', 'visible_on_recommend'] as const"
                        :key="field"
                        class="flex items-center justify-center gap-2"
                    >
                        <span class="sm:sr-only">{{
                            t(field === "visible_on_homepage" ? "common.homepage" : "admin.recommend")
                        }}</span>
                        <button
                            type="button"
                            role="switch"
                            class="admin-switch"
                            :aria-checked="!!row[field]"
                            :aria-label="
                                getDisplayName(row) +
                                ' · ' +
                                t(field === 'visible_on_homepage' ? 'common.homepage' : 'admin.recommend')
                            "
                            :disabled="updatingVisibility !== null"
                            @click="
                                handleToggleVisibility(
                                    row,
                                    field === 'visible_on_homepage' ? 'home' : 'recommend',
                                    !row[field],
                                )
                            "
                        />
                    </label>
                    <div class="actions flex justify-end">
                        <button
                            type="button"
                            class="button-icon"
                            :title="t('common.edit')"
                            :aria-label="t('common.edit') + ' ' + getDisplayName(row)"
                            @click="handleEditRow(row)"
                        >
                            <AdminIcon name="edit" class="size-4" />
                        </button>
                        <AdminActions :label="t('common.actions') + ' · ' + getDisplayName(row)">
                            <button type="button" v-if="i > 0" @click="move(i, i - 1)">{{ t("admin.up") }}</button>
                            <button type="button" v-if="i < rows.length - 1" @click="move(i, i + 1)">
                                {{ t("admin.down") }}
                            </button>
                            <button type="button" @click="copy(row)">{{ t("admin.duplicate") }}</button>
                            <button
                                type="button"
                                v-if="!row.is_special"
                                class="text-red-300"
                                :disabled="ordering"
                                @click="handleDeleteRow(row)"
                            >
                                {{ t("common.delete") }}
                            </button>
                        </AdminActions>
                    </div>
                </fieldset>
            </template>
        </div>
        <RecommendationRowForm
            v-if="showRowForm"
            :row="editingRow"
            :source="duplicate"
            :library-id="library.id"
            @close="
                showRowForm = false;
                duplicate = null;
            "
            @saved="
                handleRowSaved();
                duplicate = null;
            "
        />
    </section>
</template>
<style scoped>
.row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 110px 130px 82px;
    align-items: center;
    padding: 12px 18px;
    gap: 8px;
}
.heading {
    text-align: center;
}
.heading span:first-child {
    text-align: left;
    padding-left: 28px;
}
@media (max-width: 639px) {
    .row {
        display: flex;
        flex-wrap: wrap;
        padding: 12px;
    }
    .row > div:first-child {
        width: 100%;
    }
    .row label {
        font-size: 12px;
    }
    .heading {
        display: none;
    }
    .actions {
        margin-left: auto;
    }
}
</style>
