<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type DashboardLibrary, type Library, libraries as libraryApi } from "@/api/client";
import { runningTasks } from "@/composables/useActivity";
import { useToast } from "@/composables/useToast";
import AdminIcon from "./AdminIcon.vue";
import LibraryForm from "./LibraryForm.vue";
import LibraryItem from "./LibraryItem.vue";
import LibraryRows from "./LibraryRows.vue";

const { t } = useI18n();
const toast = useToast();

const libraries = ref<DashboardLibrary[]>([]);
const emit = defineEmits<{ librariesChange: [libraries: Library[]] }>();
watch(libraries, (list) => emit("librariesChange", list.filter((library) => library.enabled)));
const loading = ref(false);
const error = ref("");
const props = defineProps<{ createOnOpen?: boolean }>();
const showForm = ref(Boolean(props.createOnOpen));
const editingLibrary = ref<Library | null>(null);

const selectedId = ref<number>();
const selected = computed(() => libraries.value.find((l) => l.id === selectedId.value) ?? libraries.value[0]);
watch(runningTasks, (current, previous) => {
    if (previous.some((task) => task.id.startsWith("scan_library_") && !current.some((next) => next.id === task.id)))
        void loadLibraries();
});
let request = 0;
async function loadLibraries() {
    const id = ++request;
    loading.value = !libraries.value.length;
    error.value = "";
    try {
        // Use getAllLibraries() for admin management (includes all libraries, not just enabled)
        const data = await libraryApi.getAllLibraries();
        if (id === request) {
            clearDrag();
            libraries.value = data;
        }
    } catch (err: unknown) {
        if (id !== request) return;
        console.error("Failed to load libraries:", err);
        const apiErr = err as { data?: { detail?: string } };
        error.value = apiErr.data?.detail || t("libraries.loadFailed");
    } finally {
        if (id === request) loading.value = false;
    }
}

const dragged = ref<number | null>(null);
const target = ref<number | null>(null);
const ordering = ref(false);
const grid = ref<HTMLElement>();
let slots: { x: number; y: number }[] = [];

function startDrag(index: number) {
    if (ordering.value || !grid.value) return;
    // Keep the drop targets stationary even when cards slide across rows.
    slots = Array.from(grid.value.children, (element) => {
        const { x, y } = element.getBoundingClientRect();
        return { x, y };
    });
    dragged.value = target.value = index;
}

function previewStyle(index: number) {
    const from = dragged.value;
    const to = target.value;
    if (from == null || to == null || from === to) return;
    if (index < Math.min(from, to) || index > Math.max(from, to)) return;
    const destination = index === from ? to : index + Math.sign(from - to);
    return {
        transform: `translate(${slots[destination].x - slots[index].x}px, ${slots[destination].y - slots[index].y}px)`,
    };
}

function clearDrag() {
    dragged.value = null;
    target.value = null;
}

async function move(from: number | null, to: number) {
    if (ordering.value) return;
    clearDrag();
    const list = libraries.value;
    if (from == null || from === to || !list[from] || !list[to]) return;
    const next = [...list];
    next.splice(to, 0, ...next.splice(from, 1));
    selectedId.value = selected.value?.id;
    ordering.value = true;
    libraries.value = next;
    const optimistic = libraries.value;
    try {
        await libraryApi.reorder(next.map((library) => library.id));
        if (libraries.value !== optimistic) await loadLibraries();
    } catch {
        if (libraries.value === optimistic) libraries.value = list;
        toast.error(t("admin.orderFailed"));
        await loadLibraries();
    } finally {
        ordering.value = false;
    }
}

function nestedLibraries(parent: Library): string[] {
    const prefixes = (parent.paths ?? [parent.path]).map(path => path.replace(/\/+$/, "") + "/");
    return libraries.value
        .filter((child) => child.id !== parent.id && child.enabled && (child.paths ?? [child.path]).some(path => prefixes.some(prefix => path.startsWith(prefix))))
        .map((child) => child.name);
}

function handleEdit(library: Library) {
    editingLibrary.value = library;
    showForm.value = true;
}

async function handleDelete(library: Library) {
    if (!confirm(t("libraries.confirmDelete"))) {
        return;
    }

    try {
        await libraryApi.deleteLibrary(library.id);
        await loadLibraries();
        toast.success(t("libraries.deleteSuccess"));
    } catch (err: unknown) {
        console.error("Failed to delete library:", err);
        const apiErr = err as { data?: { detail?: string } };
        toast.error(apiErr.data?.detail || t("libraries.deleteFailed"));
    }
}

function handleScan(_library: Library) {
    // Show success message - scan is async, user can check Jobs panel for progress
    toast.primary(t("libraries.scanStarted"));
}

function handleSaved(saved: Library) {
    selectedId.value = saved?.id;
    toast.success(editingLibrary.value ? t("libraries.updateSuccess") : t("libraries.createSuccess"));
    showForm.value = false;
    editingLibrary.value = null;
    loadLibraries();
}

const now = ref(Date.now());
let timer: ReturnType<typeof setInterval>;
onBeforeUnmount(() => clearInterval(timer));
onMounted(() => {
    timer = setInterval(() => {
        now.value = Date.now();
    }, 60000);
    loadLibraries();
});
</script>

<template>
    <div class="library-list">
        <div class="flex flex-wrap gap-3 justify-between items-center mb-6">
            <h2 class="page-heading">{{ $t("libraries.title") }}</h2>
            <button
                type="button"
                @click="
                    showForm = true;
                    editingLibrary = null;
                "
                class="button-primary"
            >
                <AdminIcon name="plus" class="size-4" />{{ $t("libraries.add") }}
            </button>
        </div>

        <!-- Library Form Modal -->
        <LibraryForm
            v-if="showForm"
            :library="editingLibrary"
            @close="
                showForm = false;
                editingLibrary = null;
            "
            @saved="handleSaved"
        />

        <!-- Loading state -->
        <div v-if="loading" class="text-center text-gray-400 py-12">
            {{ $t("common.loading") }}
        </div>

        <!-- Error state -->
        <div v-else-if="error" class="text-center text-red-400 py-12">
            <p>{{ error }}</p>
            <button
                type="button"
                @click="loadLibraries"
                class="mt-4 px-4 py-2 text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 rounded-md"
            >
                {{ $t("common.retry") }}
            </button>
        </div>

        <!-- Empty state -->
        <div v-else-if="libraries.length === 0" class="text-center text-gray-400 py-12">
            <p>{{ $t("libraries.noLibraries") }}</p>
        </div>

        <template v-else>
            <div
                ref="grid"
                :style="{ '--library-count': libraries.length }"
                class="[--card-width:440px] [--card-gap:1rem] sm:max-w-[calc(var(--library-count)*(var(--card-width)+var(--card-gap))-var(--card-gap))] grid grid-cols-[repeat(auto-fit,minmax(min(100%,255px),1fr))] items-start gap-(--card-gap) max-sm:flex max-sm:snap-x max-sm:overflow-x-auto max-sm:p-1"
            >
                <fieldset
                    v-for="(library, index) in libraries"
                    :aria-label="library.name"
                    :key="library.id"
                    class="min-w-0 max-w-[var(--card-width)] max-sm:basis-[82%] max-sm:shrink-0 max-sm:snap-start"
                    :class="{ 'rounded-[13px] outline-2 outline-dashed outline-primary-400': target === index }"
                    @dragover.prevent="dragged !== null && (target = index)"
                    @drop.prevent="move(dragged, index)"
                >
                    <LibraryItem
                        :draggable="libraries.length > 1 && !ordering"
                        :class="{
                            'pointer-events-none': dragged !== null,
                            'opacity-15': dragged === index,
                            'motion-safe:transition-transform motion-safe:duration-200': !ordering && dragged !== index,
                        }"
                        :style="previewStyle(index)"
                        @dragstart="startDrag(index)"
                        @dragend="clearDrag"
                        :library="library"
                        :now="now"
                        :selected="selected?.id === library.id"
                        :nested="nestedLibraries(library)"
                        @select="selectedId = library.id"
                        @edit="handleEdit"
                        @delete="handleDelete"
                        @scan="handleScan"
                        @updated="loadLibraries"
                    />
                </fieldset>
            </div>
            <LibraryRows v-if="selected" :key="selected.id" :library="selected" />
        </template>
    </div>
</template>
