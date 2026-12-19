<script setup lang="ts">
import { ref } from "vue";
import type { MetadataItem, SeasonMapping } from "@/api/client";

const props = defineProps<{ item: MetadataItem }>();
const emit = defineEmits<{ save: [mappings: SeasonMapping[]] }>();
const original = (props.item.provider_data?.season_mappings ?? []) as SeasonMapping[];
const rows = ref(original.map((row) => ({ ...row })));
</script>
<template>
    <details class="rounded-sm border border-outline p-3">
        <summary class="cursor-pointer font-semibold">{{ $t("matching.mapping") }}</summary>
        <form class="mt-3 space-y-3" @submit.prevent="emit('save', rows)">
            <p class="text-sm text-muted">{{ $t("matching.mappingHelp") }}</p>
            <div v-for="(row, index) in rows" :key="index" class="flex items-end gap-2">
                <label class="field-label"
                    >{{ $t("matching.from")
                    }}<input v-model.number="row.local" required type="number" min="0" max="999" class="field-input"
                /></label>
                <label class="field-label"
                    >{{ $t("matching.id")
                    }}<input
                        v-model.trim="row.tmdb"
                        required
                        inputmode="numeric"
                        pattern="[1-9][0-9]{0,11}"
                        class="field-input"
                /></label>
                <label class="field-label"
                    >{{ $t("matching.to")
                    }}<input v-model.number="row.season" required type="number" min="0" max="999" class="field-input"
                /></label>
                <button class="button-secondary" type="button" @click="rows.splice(index, 1)">
                    {{ $t("matching.remove") }}
                </button>
            </div>
            <div class="flex gap-2">
                <button
                    class="button-secondary"
                    type="button"
                    :disabled="rows.length >= 20"
                    @click="rows.push({ local: (rows.at(-1)?.local ?? 0) + 1, tmdb: '', season: 1 })"
                >
                    {{ $t("common.add") }}
                </button>
                <button v-if="rows.length || original.length" type="submit" class="button-primary">
                    {{ $t("common.save") }}
                </button>
            </div>
        </form>
    </details>
</template>
