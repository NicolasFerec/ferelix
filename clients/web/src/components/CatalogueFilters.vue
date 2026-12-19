<script setup lang="ts">
import { ref, watch } from "vue";
import type { CatalogueFilters } from "@/api/client";
import { asGroup, newRule, validRule } from "@/services/catalogueRules";
import CatalogueRuleInput from "./CatalogueRuleInput.vue";

const props = defineProps<{ libraryId: number; kind: "movie" | "series"; live?: boolean; initialRule?: boolean }>();
const filters = defineModel<CatalogueFilters>({ required: true });
const group = ref(asGroup(filters.value));
const legacyGenres = ref(filters.value.genres?.length > 1 ? filters.value.genres : []);
if ((props.live || props.initialRule) && !group.value.rules.length && !legacyGenres.value.length) group.value.rules.push(newRule());

// The initial title field can be left blank for an unfiltered recommendation.
function optionalTitle(index: number) {
  return props.initialRule && index === 0 && group.value.rules[index]?.field === "title";
}

let submitted = JSON.stringify(filters.value);
watch(filters, next => {
  if (JSON.stringify(next) === submitted) return;
  submitted = JSON.stringify(next);
  group.value = asGroup(next);
  legacyGenres.value = next.genres?.length > 1 ? next.genres : [];
});
watch([group, legacyGenres], (_, __, cleanup) => {
  const {mode} = group.value;
  const rules = group.value.rules.filter(validRule);
  if (!props.live && group.value.rules.some((rule, index) => !optionalTitle(index) && !validRule(rule))) return;
  const next: CatalogueFilters = {};
  if (filters.value.available_titles) next.available_titles = true;
  if (filters.value.technology) next.technology = filters.value.technology;
  if (filters.value.row_id) next.row_id = filters.value.row_id;
  if (rules.length) next.advanced = { mode, rules: rules.map(rule => ({...rule})) };
  if (legacyGenres.value.length) next.genres = [...legacyGenres.value];
  if (JSON.stringify(next) === submitted) return;
  const submit = () => {
    submitted = JSON.stringify(next);
    filters.value = next;
  };
  if (!props.live || !rules.length) submit();
  else {
    const timer = setTimeout(submit, 250);
    cleanup(() => clearTimeout(timer));
  }
}, {deep:true});
</script>

<template>
  <div class="@container space-y-3 text-sm">
    <div class="flex flex-wrap items-center gap-2">
      <select v-model="group.mode" :aria-label="$t('rules.mode')" class="field-input w-auto max-w-full text-sm">
        <option value="and">{{ $t('rules.and') }}</option>
        <option value="or">{{ $t('rules.or') }}</option>
      </select>
      <button type="button" class="button-icon" :title="$t('rules.add')" :aria-label="$t('rules.add')" :disabled="group.rules.length >= 20"
        @click="group.rules.push(newRule())">
        <svg aria-hidden="true" class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3v18M3 12h18"/></svg>
      </button>
    </div>
    <div v-if="legacyGenres.length" class="flex items-center gap-3">
      {{ $t('rules.legacyGenres') }} {{ legacyGenres.join(', ') }}
      <button type="button" class="text-primary-300" @click="legacyGenres = []">{{ $t('common.delete') }}</button>
    </div>
    <div v-for="(_,index) in group.rules" :key="index" class="flex items-center gap-2">
      <div class="grid min-w-0 flex-1 grid-cols-2 gap-2 @2xl:grid-cols-[1fr_1fr_1.7fr]">
        <CatalogueRuleInput :optional="optionalTitle(index)" v-model="group.rules[index]" :library-id="libraryId" :kind="kind" />
      </div>
      <button type="button" class="button-icon" :aria-label="$t('rules.remove')" :title="$t('rules.remove')" @click="group.rules.splice(index,1)">
        <svg aria-hidden="true" class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 12h18"/></svg>
      </button>
    </div>
  </div>
</template>
