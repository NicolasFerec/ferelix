<script setup lang="ts">
import { ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { reader } from "@/api/client";
import BackLink from "@/components/BackLink.vue";
import ItemCredits from "@/components/ItemCredits.vue";
import ItemHeading from "@/components/ItemHeading.vue";
import LoadingSkeleton from "@/components/LoadingSkeleton.vue";
import MenuBar from "@/components/MenuBar.vue";
import PosterImage from "@/components/PosterImage.vue";
import SeriesStatusBanner from "@/components/SeriesStatusBanner.vue";
import TrailerButton from "@/components/TrailerButton.vue";
import UnavailableButton from "@/components/UnavailableButton.vue";
import WatchlistButton from "@/components/WatchlistButton.vue";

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
        <p v-if="failed" role="alert">{{ $t('reader.failed') }} <button type="button" class="button-secondary" @click="revision++">{{ $t('common.retry') }}</button></p>
        <LoadingSkeleton v-else-if="!item" layout="detail" :kind="String(route.params.kind)" />
        <div v-else class="detail-intro">
          <div class="detail-poster relative aspect-2/3 self-start overflow-hidden rounded-sm bg-surface">
            <PosterImage eager :src="item.poster_url" alt="" />
            <SeriesStatusBanner v-if="item.kind === 'series'" :status="item.series_status" />
          </div>
          <div class="min-w-0 flex-1 space-y-5">
            <ItemHeading :item="item" />
            <div class="flex flex-wrap items-start gap-3">
              <UnavailableButton />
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
