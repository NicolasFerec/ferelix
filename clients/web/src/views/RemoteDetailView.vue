<script setup lang="ts">
import LoadingSkeleton from "@/components/LoadingSkeleton.vue";
import SeriesStatusBanner from "@/components/SeriesStatusBanner.vue";
import BackLink from "@/components/BackLink.vue";
import { ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { reader } from "@/api/client";
import ItemHeading from "@/components/ItemHeading.vue";
import ItemCredits from "@/components/ItemCredits.vue";
import MenuBar from "@/components/MenuBar.vue";
import WatchlistButton from "@/components/WatchlistButton.vue";
import TrailerButton from "@/components/TrailerButton.vue";

const route = useRoute();
const { locale } = useI18n();
const item = ref<Awaited<ReturnType<typeof reader.remoteDetail>>>();
const failed = ref(false);
const revision = ref(0);

watch([() => route.params.kind, () => route.params.id, locale, revision], async ([kind, id, language], _, cleanup) => {
  const controller = new AbortController();
  cleanup(() => controller.abort());
  item.value = undefined;
  failed.value = false;
  try {
    const { language: code, region } = new Intl.Locale(language).maximize();
    const result = await reader.remoteDetail(kind === "series" ? "series" : "movie", Number(id), region ? code + "-" + region : code, controller.signal);
    if (!controller.signal.aborted) item.value = result;
  } catch {
    if (!controller.signal.aborted) failed.value = true;
  }
}, { immediate: true });
</script>

<template>
  <MenuBar />
  <main id="main-content">
    <div class="relative overflow-hidden">
      <img v-if="item?.backdrop_url" :src="item.backdrop_url" referrerpolicy="no-referrer" alt="" class="pointer-events-none absolute inset-0 size-full object-cover object-top opacity-20" />
      <div class="pointer-events-none absolute inset-0 bg-linear-to-t from-background via-background/60 to-transparent"></div>
      <div class="page-shell relative">
        <BackLink class="mb-5" />
        <p v-if="failed" role="alert">{{ $t('reader.failed') }} <button class="button-secondary" @click="revision++">{{ $t('common.retry') }}</button></p>
        <LoadingSkeleton v-else-if="!item" layout="detail" />
        <div v-else class="flex flex-col gap-8 md:flex-row">
          <div v-if="item.poster_url || item.series_status" class="relative aspect-2/3 w-40 shrink-0 self-start overflow-hidden rounded-sm bg-surface sm:w-48 md:w-56">
            <img v-if="item.poster_url" :src="item.poster_url" referrerpolicy="no-referrer" alt="" class="size-full object-cover" />
            <SeriesStatusBanner v-if="item.kind === 'series'" :status="item.series_status" />
          </div>
          <div class="min-w-0 flex-1 space-y-5">
            <ItemHeading :item="item" />
            <div class="flex flex-wrap items-start gap-3">
              <button type="button" disabled class="button-primary cursor-not-allowed opacity-60">{{ $t('reader.unavailable') }}</button>
              <WatchlistButton :key="item.kind + route.params.id" :target="{kind: item.kind, tmdb_id: Number(route.params.id)}"
                :language="item.metadata_locale" :in-watchlist="!!item.in_watchlist" @updated="item.in_watchlist = $event" />
              <TrailerButton v-if="item.trailer" :trailer="item.trailer" :title="item.title" />
            </div>
            <p v-if="item.tagline" class="text-base italic text-gray-300">{{ item.tagline }}</p>
            <p v-if="item.overview" class="max-w-3xl whitespace-pre-line text-sm leading-7 text-gray-300">{{ item.overview }}</p>
          </div>
        </div>
      </div>
    </div>
    <ItemCredits v-if="item" remote :credits="item.credits" />
  </main>
</template>
