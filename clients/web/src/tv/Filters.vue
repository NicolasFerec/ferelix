<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { type CatalogueFacet, items } from "../api/client";
import {
    compatible,
    fields,
    fieldTypes,
    newRule,
    operators,
    parseGroup,
    type RuleField,
    validRule,
} from "../services/ruleFields";
import Panel from "./Panel.vue";

const props = defineProps<{ query: string }>();
const emit = defineEmits<{ close: []; apply: [query: string, offset?: number] }>();
const { t } = useI18n();
const initial = new URLSearchParams(props.query);
const params = ref<Record<string, string>>({ watched: "", preset: "", ...Object.fromEntries(initial) });
const genres = ref(initial.getAll("genres"));
const group = ref<NonNullable<ReturnType<typeof parseGroup>>>(
    parseGroup(initial.get("advanced")) ?? { mode: "and", rules: [] },
);
const facet = ref("genre"),
    term = ref(""),
    values = ref<string[]>([]),
    page = ref(0),
    failed = ref(false);
let request = 0;
async function lookup(n: number) {
    const seq = ++request;
    const query = {
        field: facet.value as CatalogueFacet,
        library_id: Number(params.value.library_id),
        kind: params.value.kind as "movie" | "series",
        skip: n * 50,
        limit: 51,
        q: term.value,
    };
    failed.value = false;
    try {
        const data = await items.filterValues(query, AbortSignal.timeout(30000));
        if (seq === request) {
            values.value = data;
            page.value = n;
        }
    } catch {
        if (seq === request) failed.value = true;
    }
}
function select(value: string) {
    const key = facet.value;
    if (key === "year" || key === "decade") {
        params.value.year_from = value;
        params.value.year_to = String(Number(value) + (key === "decade" ? 9 : 0));
    } else if (key === "genre") {
        if (!genres.value.includes(value) && genres.value.length < 30) genres.value.push(value);
    } else params.value[key] = value;
}
const advanced = computed(() => {
    const { year_from: from, year_to: to, min_score: score } = params.value;
    return (
        (!from || /^[1-9]\d{0,3}$/.test(from)) &&
        (!to || /^[1-9]\d{0,3}$/.test(to)) &&
        (!from || !to || Number(from) <= Number(to)) &&
        (!score || (/^\d{1,3}$/.test(score) && Number(score) <= 100)) &&
        group.value.rules.every(validRule)
    );
});
function submit(reset = false) {
    const result = new URLSearchParams(initial);
    result.delete("genres");
    if (!reset) for (const genre of genres.value) result.append("genres", genre);
    for (const key of [
        "year_from",
        "year_to",
        "min_score",
        "watched",
        "preset",
        "director",
        "actor",
        "technology",
    ]) {
        if (!reset && params.value[key]) result.set(key, params.value[key]);
        else result.delete(key);
    }
    result.delete("advanced");
    if (!reset && group.value.rules.length) result.set("advanced", JSON.stringify(group.value));
    emit("apply", result.toString());
}
function change(index: number, field: RuleField) {
    group.value.rules[index] = newRule(field);
}
</script>
<template>
    <Panel @close="emit('close')">
        <h2>{{ t("web.filters.title") }}</h2>
        <select v-model="params.watched" :aria-label="t('web.filters.status')">
            <option value="">{{ t("web.filters.all") }}</option>
            <option value="true">{{ t("web.filters.watched") }}</option>
            <option value="false">{{ t("web.filters.unwatched") }}</option>
        </select>
        <select v-model="params.preset" :aria-label="t('web.filters.title')">
            <option value="">{{ t("web.filters.everything") }}</option>
            <option v-for="p in ['unmatched', 'duplicates']" :key="p" :value="p">
                {{ t("web.filters." + p) }}
            </option>
        </select>
        <label v-for="(key, i) in ['year_from', 'year_to', 'min_score']" :key="key"
            >{{ t("web.filters." + ["from", "to", "score"][i]) }}
            <input v-model="params[key]" inputmode="numeric" maxlength="4"
        /></label>
        <select
            v-model="facet"
            @change="
                request++;
                values = [];
                term = '';
            "
        >
            <option
                v-for="f in ['genre', 'year', 'decade', 'director', 'actor', 'technology']"
                :key="f"
                :value="f"
            >
                {{ t("web.filters." + f) }}
            </option>
        </select>
        <input v-model="term" :placeholder="t('web.filters.search', { field: t('web.filters.' + facet) })" />
        <button type="button" @click="lookup(0)">{{ t("search") }}</button>
        <p v-if="failed" class="error">{{ t("error") }}</p>
        <div>
            <button type="button" v-for="value in values.slice(0, 50)" :key="value" @click="select(value)">
                {{ value }}
            </button>
            <button type="button" v-if="page && values.length" @click="lookup(page - 1)">
                {{ t("prev") }}</button><button type="button" v-if="values.length > 50" @click="lookup(page + 1)">
                {{ t("more") }}
            </button>
        </div>
        <button type="button" v-for="(genre, index) in genres" :key="genre" @click="genres.splice(index, 1)">
            {{ genre }} ×
        </button>
        <template v-for="key in ['actor', 'director', 'technology']" :key="key"
            ><button type="button" v-if="params[key]" @click="params[key] = ''">
                {{ params[key] }} ×
            </button></template
        >
        <h2>{{ t("web.filters.advanced") }}</h2>
        <select v-model="group.mode">
            <option value="and">{{ t("web.rules.and") }}</option>
            <option value="or">{{ t("web.rules.or") }}</option>
        </select>
        <div v-for="(rule, i) in group.rules" :key="i" class="panel-row">
            <select
                :value="rule.field"
                @change="change(i, ($event.target as HTMLSelectElement).value as RuleField)"
            >
                <option v-for="f in fields" :key="f" :value="f">{{ t("web.rules.fields." + f) }}</option>
            </select>
            <select v-model="rule.op">
                <option v-for="op in operators(rule.field)" :key="op" :value="op">
                    {{ t("web.rules.ops." + op) }}
                </option>
            </select>
            <select
                v-if="compatible(rule.field).length"
                v-model="rule.other"
                @change="rule.value = rule.other ? undefined : newRule(rule.field).value"
            >
                <option :value="undefined">{{ t("web.rules.value") }}</option>
                <option v-for="f in compatible(rule.field)" :key="f" :value="f">
                    {{ t("web.rules.fields." + f) }}
                </option>
            </select>
            <template v-if="!rule.other">
                <select v-if="fieldTypes[rule.field] === 'flag'" v-model="rule.value">
                    <option :value="true">{{ t("web.rules.yes") }}</option>
                    <option :value="false">{{ t("web.rules.no") }}</option>
                </select>
                <input
                    v-else-if="['text', 'date'].includes(fieldTypes[rule.field])"
                    v-model="rule.value"
                    :type="fieldTypes[rule.field] === 'date' ? 'date' : 'text'"
                    maxlength="250"
                />
                <input v-else v-model.number="rule.value" inputmode="numeric" />
            </template>
            <button type="button" @click="group.rules.splice(i, 1)">{{ t("web.rules.remove") }}</button>
        </div>
        <button type="button" v-if="group.rules.length < 20" @click="group.rules.push(newRule())">
            {{ t("web.rules.add") }}
        </button>
        <button type="button" @click="submit(true)">{{ t("web.filters.reset") }}</button>
        <button class="primary" type="button" :disabled="!advanced" @click="submit()">
            {{ t("common.confirm") }}
        </button>
    </Panel>
</template>
