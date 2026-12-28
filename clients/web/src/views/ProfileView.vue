<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { items, type ReaderActivity, reader, type TasteList } from "@/api/client";
import LoadingSkeleton from "@/components/LoadingSkeleton.vue";
import MediaIssues from "@/components/MediaIssues.vue";
import MenuBar from "@/components/MenuBar.vue";
import ModalDialog from "@/components/ModalDialog.vue";
import PosterImage from "@/components/PosterImage.vue";
import StarRating from "@/components/StarRating.vue";
import TasteEditor from "@/components/TasteEditor.vue";
import { useUser } from "@/composables/useUser";

const { user } = useUser();
const { locale, t } = useI18n();
const tastes = ref<TasteList>();
const editing = ref(false);
const activity = ref<ReaderActivity[]>([]);
const removing = ref<ReaderActivity>();
const busy = ref(false);
const failed = ref(false);
const removeError = ref(false);
const more = ref(false);
const pageSize = 30;
let generation = 0;
async function load(append=false) {
  const request = ++generation;
  failed.value = false;
  busy.value = true;
  try {
    const [page, list] = await Promise.all([
      reader.activity(append ? activity.value.length : 0, pageSize + 1),
      append && tastes.value ? tastes.value : reader.tastes(),
    ]);
    if (request !== generation) return;
    tastes.value = list;
    more.value = page.length > pageSize;
    activity.value = [...(append ? activity.value : []), ...page.slice(0,pageSize)];
  } catch {
    if (request === generation) failed.value = true;
  } finally {
    if (request === generation) busy.value = false;
  }
}
function title(entry: ReaderActivity) {
  const item = entry.item;
  return [entry.series_title, item.kind==="episode" ? t("items.episodeNumber",{ season:item.season_number??"?",episode:item.episode_number??"?" }) : "",item.title].filter(Boolean).join(" · ");
}
async function remove() {
  const entry = removing.value;
  if (!entry || busy.value) return;
  busy.value = true;
  try {
    if (entry.kind === "rating") await reader.rate(entry.item.id, null);
    else await items.setWatched(entry.item.id, false, entry.item.state_revision ?? 0);
    removing.value = undefined;
    await load();
  } catch {
    removeError.value = true;
    busy.value = false;
  }
}
onMounted(() => load());
</script>

<template>
  <MenuBar />
  <main id="main-content" class="page-shell space-y-9">
    <header class="flex items-center gap-3 sm:gap-4">
      <div class="grid size-14 shrink-0 place-items-center sm:size-16 overflow-hidden rounded-full bg-primary-500/20 text-2xl font-semibold text-primary-300">
        <img v-if="user?.profile_image_url" :src="items.artworkUrl(user.profile_image_url) ?? undefined" class="size-full object-cover" alt="" />
        <span v-else>{{ user?.username?.slice(0,2).toUpperCase() }}</span>
      </div>
      <h1 class="page-heading min-w-0 wrap-anywhere">{{ user?.username }}</h1>
      <RouterLink to="/settings" class="button-secondary ml-auto shrink-0 gap-2">
        <svg aria-hidden="true" class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m15 5 4 4M4 20l4.5-1 11-11a2.8 2.8 0 0 0-4-4l-11 11L4 20Z" /></svg>
        {{ $t('reader.editProfile') }}
      </RouterLink>
    </header>
    <MediaIssues mine />
    <RouterLink to="/devices" class="button-secondary">{{ $t("accounts.devices") }}</RouterLink>
    <section v-if="tastes || !failed" class="surface-panel space-y-4 overflow-hidden p-5 sm:p-6">
      <div class="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 class="text-xl font-semibold">{{ $t('reader.tastes') }}</h2>
          <template v-if="tastes && !tastes.titles.length">
            <p class="mt-1 text-sm">{{ $t('reader.recommendations') }}</p>
            <p class="mt-1 text-sm text-muted">{{ $t('reader.hint') }}</p>
          </template>
        </div>
        <button type="button" class="button-primary" :disabled="busy || !tastes" @click="editing=true">{{ $t(tastes && !tastes.titles.length ? 'reader.choose' : 'reader.edit') }}</button>
      </div>
      <LoadingSkeleton v-if="!tastes" layout="favorites" />
      <ul v-else-if="tastes.titles.length" class="flex gap-(--poster-gap) overflow-x-auto pb-2">
        <li v-for="taste in tastes.titles" :key="taste.key" class="poster-tile">
          <div class="grid aspect-2/3 place-items-center overflow-hidden rounded-sm bg-black/40 text-3xl text-muted"><PosterImage :src="taste.poster ? reader.posterUrl(taste.poster) : null" /></div>
          <p class="mt-2 truncate text-sm font-medium" :title="taste.title">{{ taste.title }}</p>
          <p class="text-xs text-muted">{{ [$t('items.kind.'+taste.key.split(':')[1]),taste.year].filter(Boolean).join(' · ') }}</p>
        </li>
      </ul>
    </section>
    <section v-if="tastes || failed">
      <h2 class="mb-4 text-xl font-semibold">{{ $t('reader.activity') }}</h2>
      <p v-if="failed" role="alert">{{ $t('reader.failed') }} <button type="button" class="underline" @click="load()">{{ $t('common.retry') }}</button></p>
      <p v-else-if="!busy && !activity.length" class="text-sm text-muted">{{ $t('reader.empty') }}</p>
      <ul>
        <li v-for="entry in activity" :key="entry.kind+entry.item.id" class="flex items-center gap-4 border-t border-outline py-4">
          <RouterLink :to="{ path:'/items/'+entry.item.id, state:{previewId:entry.item.id,previewKind:entry.item.kind} }" tabindex="-1" aria-hidden="true" class="w-14 shrink-0 overflow-hidden rounded-sm bg-black" :class="entry.item.kind==='episode'?'aspect-video sm:w-24':'aspect-2/3'">
            <PosterImage :src="items.artworkUrl(entry.item.poster_url)" />
          </RouterLink>
          <div class="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
            <div class="min-w-0">
              <RouterLink class="font-semibold hover:underline" :to="{ path:'/items/'+entry.item.id, state:{previewId:entry.item.id,previewKind:entry.item.kind} }">{{ title(entry) }}</RouterLink>
              <p class="mt-1 text-sm text-muted">{{ $t('reader.'+entry.kind) }} · <time :datetime="entry.date">{{ new Date(entry.date).toLocaleString(locale,{dateStyle:'medium',timeStyle:'short'}) }}</time></p>
            </div>
            <StarRating v-if="entry.kind==='rating'" :item-id="entry.item.id" :stars="entry.stars" :title="title(entry)" @saved="load()" />
            <span v-if="entry.kind==='partial'" class="flex items-center gap-3 text-sm text-muted">
              <progress max="100" :value="entry.item.progress_percent" :aria-label="$t('reader.partial')" class="h-1 w-20 accent-primary-500" />
              {{ ((entry.item.progress_percent??0)/100).toLocaleString(locale,{style:'percent'}) }}
            </span>
          </div>
          <button type="button" class="button-icon shrink-0" :disabled="busy" :aria-label="$t('reader.remove',{title:title(entry),kind:$t('reader.'+entry.kind)})" @click="removing=entry;removeError=false">
            <svg class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3m4 0-1 15H6L5 6m5 4v7m4-7v7"/></svg>
          </button>
        </li>
      </ul>
      <p v-if="busy" role="status">{{ $t('common.loading') }}</p>
      <button type="button" v-else-if="more" class="button-secondary mt-4" @click="load(true)">{{ $t('reader.more') }}</button>
    </section>
    <TasteEditor v-if="editing && tastes" :initial="tastes" @close="editing=false" @saved="tastes=$event; editing=false" />
    <ModalDialog v-if="removing" :label="title(removing)" width="sm" :busy="busy" @close="removing=undefined">
      <p>{{ $t(removing.kind==='rating'?'reader.removeRating':'reader.removeView') }}</p>
      <p v-if="removeError" role="alert">{{ $t('reader.failed') }}</p>
      <template #footer>
        <button type="button" class="button-secondary" :disabled="busy" @click="removing=undefined">{{ $t('common.cancel') }}</button>
        <button type="button" class="button-primary" :disabled="busy" @click="remove">{{ $t('common.delete') }}</button>
      </template>
    </ModalDialog>
  </main>
</template>
