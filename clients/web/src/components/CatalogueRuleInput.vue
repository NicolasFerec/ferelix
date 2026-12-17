<script setup lang="ts">
import { computed, ref, useId, watch } from "vue";
import { type CatalogueRule, items } from "@/api/client";
import { bounds, compatible, fields, fieldTypes, newRule, operators, type RuleField } from "@/services/catalogueRules";

const props = defineProps<{ libraryId: number; kind: "movie" | "series"; optional?: boolean }>();
const rule = defineModel<CatalogueRule>({ required: true });
const type = computed(() => fieldTypes[rule.value.field]);
const alternatives = computed(() => compatible(rule.value.field));
const suggestions = ref<string[]>([]);
const list = useId();
const editing = ref(false);
function changeSource(event: Event) {
  const other = (event.target as HTMLSelectElement).value as RuleField;
  const { field, op } = rule.value;
  rule.value = other ? { field, op, other } : { ...newRule(field), op };
}
watch([editing, () => rule.value.field, () => rule.value.value, () => props.libraryId], ([active, field, value, id], _, cleanup) => {
  suggestions.value = [];
  if (!active || (field !== "genre" && field !== "actor" && field !== "director")) return;
  const controller = new AbortController();
  const timer = setTimeout(async () => {
    try {
      const result = await items.filterValues({library_id:id, kind:props.kind,field,q:String(value ?? ""),limit:25},controller.signal);
      if (!controller.signal.aborted) suggestions.value = result;
    } catch {
      // Free text works even when suggestions cannot load.
    }
  }, 200);
  cleanup(() => {clearTimeout(timer); controller.abort();});
});
</script>

<template>
  <select class="field-input text-sm" :aria-label="$t('rules.field')" :value="rule.field"
    @change="rule = newRule(($event.target as HTMLSelectElement).value as RuleField)">
    <option v-for="field in fields" :key="field" :value="field">{{ $t('rules.fields.' + field) }}</option>
  </select>
  <select v-model="rule.op" class="field-input text-sm" :aria-label="$t('rules.operator')">
    <option v-for="op in operators(rule.field)" :key="op" :value="op">{{ $t('rules.ops.' + op) }}</option>
  </select>
  <div class="col-span-2 flex min-w-0 items-center gap-2 @2xl:col-span-1">
    <select v-if="alternatives.length" class="field-input text-sm" :class="{ 'max-w-28': !rule.other }"
      :aria-label="$t('rules.compare')" :value="rule.other ?? ''" @change="changeSource">
      <option value="">{{ $t('rules.value') }}</option>
      <optgroup :label="$t('rules.other')">
        <option v-for="other in alternatives" :key="other" :value="other">{{ $t('rules.fields.' + other) }}</option>
      </optgroup>
    </select>
    <template v-if="!rule.other">
      <select v-if="type === 'flag'" v-model="rule.value" class="field-input text-sm" :aria-label="$t('rules.value')">
        <option :value="true">{{ $t('rules.yes') }}</option>
        <option :value="false">{{ $t('rules.no') }}</option>
      </select>
      <input v-else-if="type === 'text'" v-model="rule.value" :list="list" maxlength="250" :required="!optional" pattern=".*\S.*"
        :aria-label="$t('rules.value')" class="field-input min-w-0 text-sm" @focus="editing = true" @blur="editing = false" />
      <input v-else-if="type === 'date'" v-model="rule.value" type="date" min="0001-01-01" max="9999-12-31"
        :aria-label="$t('rules.value')" required class="field-input min-w-0 text-sm" />
      <input v-else v-model.number="rule.value" type="number" v-bind="bounds(rule.field)"
        :aria-label="$t('rules.value')" required class="field-input min-w-0 text-sm" />
      <datalist :id="list"><option v-for="name in suggestions" :key="name" :value="name" /></datalist>
    </template>
  </div>
</template>
