<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { type PersonDetail, reader } from "@/api/client";
import BackLink from "@/components/BackLink.vue";
import LoadingSkeleton from "@/components/LoadingSkeleton.vue";
import MenuBar from "@/components/MenuBar.vue";
import PersonFilmography from "@/components/PersonFilmography.vue";

const route = useRoute();
const { locale, t, te } = useI18n();
const person = ref<PersonDetail>();
const profession = computed(() => {
  const department = person.value?.known_for_department;
  if (!department) return "";
  const gender = person.value?.gender;
  const variant = `reader.professions.${gender}.${department}`;
  if ((gender === "male" || gender === "female") && te(variant)) return t(variant);
  const key = `reader.professions.default.${department}`;
  return te(key) ? t(key) : department;
});
const failed = ref(false);
const reload = ref(0);
const expanded = ref(false);
function calendarDate(value?: string | null) {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) && date.toISOString().startsWith(value) ? date : null;
}

const details = computed(() => {
  const p = person.value;
  if (!p) return "";
  const birth = calendarDate(p.birthday);
  const death = calendarDate(p.deathday);
  const format = new Intl.DateTimeFormat(locale.value, { dateStyle: "long", timeZone: "UTC" });
  let dates = [birth, death].filter(date => date !== null).map(date => format.format(date)).join(" – ");
  if (birth && (!p.deathday || death)) {
    const now = new Date();
    const end = death ?? new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
    const beforeBirthday = end.getUTCMonth() < birth.getUTCMonth() ||
      (end.getUTCMonth() === birth.getUTCMonth() && end.getUTCDate() < birth.getUTCDate());
    const age = end.getUTCFullYear() - birth.getUTCFullYear() - Number(beforeBirthday);
    if (age >= 0) dates += ` (${t("reader.age", age)})`;
  }
  return [dates, p.birthplace].filter(Boolean).join(" · ");
});
watch([() => route.params.id, locale, reload], async ([id, language], old, cleanup) => {
  const controller = new AbortController();
  cleanup(() => controller.abort());
  if (old?.[0] !== id) {
    person.value = undefined;
    expanded.value = false;
  }
  failed.value = false;
  try {
    const result = await reader.person(Number(id), language, controller.signal);
    if (!controller.signal.aborted) person.value = result;
  } catch {
    if (!controller.signal.aborted) failed.value = true;
  }
}, { immediate: true });
</script>

<template>
  <MenuBar />
  <main id="main-content" class="page-shell space-y-9">
    <BackLink />
    <p v-if="failed" role="alert">{{ $t('reader.failed') }} <button type="button" class="underline" @click="reload++">{{ $t('common.retry') }}</button></p>
    <LoadingSkeleton v-else-if="!person" layout="person" />
    <template v-if="person">
      <header class="person-intro">
        <img v-if="person.portrait" :src="person.portrait" referrerpolicy="no-referrer" alt="" width="192" height="288" class="person-portrait" />
        <div v-else aria-hidden="true" class="person-portrait grid place-items-center">
          <svg aria-hidden="true" class="w-3/5 text-white/25" viewBox="0 0 24 24" fill="currentColor"><circle cx="12" cy="8" r="5"/><path d="M2 22a10 8 0 0 1 20 0Z"/></svg>
        </div>
        <div class="max-w-3xl space-y-3">
          <div>
            <h1 class="page-heading">{{ person.name }}</h1>
            <p v-if="profession" class="mt-1 text-lg font-semibold text-gray-300">
              {{ profession }}
            </p>
          </div>
          <p v-if="details" class="text-sm text-muted">{{ details }}</p>
          <p v-if="person.offline" class="text-sm text-muted">{{ $t('reader.offline') }}</p>
          <p v-if="person.biography" class="whitespace-pre-line text-sm leading-7 text-gray-300" :class="{'line-clamp-6': !expanded && person.biography.length>400}">{{ person.biography }}</p>
          <button type="button" v-if="person.biography && person.biography.length>400" class="text-sm text-primary-300" :aria-expanded="expanded" @click="expanded=!expanded">{{ $t(expanded?'reader.less':'reader.more') }}</button>
        </div>
      </header>
      <PersonFilmography :key="route.params.id.toString()" :person="person" @changed="reload++" />
    </template>
  </main>
</template>
