<script setup lang="ts">
import { useCatalogueRefresh } from "@/composables/useActivity";
import { computed, onUnmounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import { type ItemCard, type ItemDetail, items, type MediaFile, media } from "@/api/client";
import ItemCredits from "@/components/ItemCredits.vue";
import ItemCardView from "@/components/ItemCard.vue";
import PlaybackTrackOptions, { type TrackSelection } from "@/components/PlaybackTrackOptions.vue";
import ItemMetadataActions from "@/components/ItemMetadataActions.vue";
import MenuBar from "@/components/MenuBar.vue";
import TrailerButton from "@/components/TrailerButton.vue";
import WatchlistButton from "@/components/WatchlistButton.vue";
import WatchStateMenu from "@/components/WatchStateMenu.vue";
import { useUser } from "@/composables/useUser";
import { safeReturnTo } from "@/services/authNavigation";
import { directorNames, formatDirectors, formatReleaseDate } from "@/services/mediaDisplay";

import WatchedBadge from "@/components/WatchedBadge.vue";
import PosterOverlay from "@/components/PosterOverlay.vue";
import MetadataEditor from "@/components/MetadataEditor.vue";
const {t,locale}=useI18n();
const route=useRoute();
const router=useRouter();
const {isAdmin}=useUser();
const item=ref<ItemDetail|null>(null);
const loading=ref(true);
const error=ref("");
const revision=ref(0);
const editing=ref(false);
const editingSeason=ref(false);
const associating=ref(false);
const seasons=ref<ItemCard[]>([]);
const seasonsMore=ref(false);
const seasonsLoading=ref(false);
const seasonsError=ref("");
const selectedSeason=ref<number|null>(null);
const deepSeason=ref<ItemCard|null>(null);
const displaySeasons=computed(()=>deepSeason.value && !seasons.value.some(season=>season.id===deepSeason.value?.id) ? [...seasons.value,deepSeason.value] : seasons.value);
const activeSeason = computed(() => displaySeasons.value.find(season => season.id === selectedSeason.value));
let seasonSelectionRevision=0;
const children=ref<ItemCard[]>([]);
const childrenLoading=ref(false);
const childrenError=ref("");
const hasNext=ref(false);
const continuation=ref<Awaited<ReturnType<typeof items.continuation>>|null>(null);
const continuationError=ref("");
let itemRequest:AbortController|undefined;
let childrenRequest:AbortController|undefined;
const page=computed(()=>Math.max(1,Math.min(1000000,Math.floor(Number(route.query.page)||1))));
const backLocation=computed(()=>route.query.returnTo ? safeReturnTo(route.query.returnTo) : item.value?.parent_id ? `/items/${item.value.parent_id}` : "/");
const poster=computed(()=>items.artworkUrl(item.value?.poster_url));
const covers=computed(()=>item.value?.kind==="collection" && !poster.value
  ? children.value.flatMap(child=>child.poster_url ? [items.artworkUrl(child.poster_url) as string] : []).slice(0,4)
  : []);
const backdrop=computed(()=>items.artworkUrl(item.value?.backdrop_url));
const directors = computed(() => item.value?.kind === "movie" ? formatDirectors(directorNames(item.value.credits), locale.value) : "");
const ratingLabel = computed(() => {
  const media = item.value;
  if (!media?.age_rating) return "";
  const region = media.metadata_locale.split("-")[1];
  const country = new Intl.DisplayNames([locale.value], { type: "region" }).of(region);
  return t("mediaDetail.ageRating", { country, rating: media.age_rating });
});
const runtime = computed(() => {
  if (item.value?.kind !== "movie" || !item.value.duration_seconds) return "";
  const minutes = Math.floor(item.value.duration_seconds / 60);
  return minutes >= 60
    ? t("mediaDetail.duration.hoursMinutes", { hours: Math.floor(minutes / 60), minutes: minutes % 60 })
    : t("mediaDetail.duration.minutes", { minutes });
});
const playable=computed(()=>item.value?.kind === "series" || item.value?.kind === "season" ? continuation.value?.status === "ready" ? continuation.value.item : null : item.value?.availability === "available" && item.value.playable_file_id ? item.value : null);
const playableFileId = computed(() => playable.value?.playable_file_id);
const trackFile = ref<MediaFile>();
const tracks = ref<TrackSelection>({});
const tracksRequested = ref(false);
const tracksError = ref(false);
const tracksRetry = ref(0);
watch(playableFileId, () => {
  trackFile.value = undefined;
  tracks.value = {};
}, { flush: "sync" });
watch([playableFileId, tracksRequested, tracksRetry], async ([id, requested], _, onCleanup) => {
  if (!id || !requested) return;
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  tracksError.value = false;
  try {
    const result = await media.getMediaFile(id, controller.signal);
    if (!controller.signal.aborted && playableFileId.value === id) trackFile.value = result;
  } catch {
    if (!controller.signal.aborted) tracksError.value = true;
  }
});
const playLabel = computed(() => t(playable.value?.resume_active ? "mediaDetail.resume" : item.value?.kind === "series" || item.value?.kind === "season" ? "items.continue" : "mediaDetail.play"));
const playLocation=computed(()=>({name:"player",params:{id:String(playable.value?.playable_file_id)},query:{...tracks.value,item:String(playable.value?.id),position:String(continuation.value?.status === "ready" ? continuation.value.position_seconds : playable.value?.position_seconds ?? 0),returnTo:route.fullPath}}));
const childrenParent=computed(()=>item.value?.kind === "series" ? selectedSeason.value : item.value?.kind === "season" ? item.value.id : null);
const hasChildren=computed(()=>item.value && ["series","season","collection"].includes(item.value.kind));
const genres = computed(() => item.value?.genres
  .map(genre => typeof genre.name === "string" ? genre.name.trim() : "")
  .filter(Boolean).join(", "));
async function selectSeasonFromQuery(signal:AbortSignal){
  const selection=++seasonSelectionRevision;
  const parent=item.value?.id;
  const requested=Number(route.query.season);
  let chosen=seasons.value.find(season=>season.id===requested);
  if(!chosen && Number.isInteger(requested) && requested>0){
    const result=await items.get(requested,signal).catch(()=>null);
    signal.throwIfAborted();
    if(result?.kind==="season" && result.parent_id===parent)chosen=result;
  }
  if(signal.aborted || selection!==seasonSelectionRevision)return;
  deepSeason.value=chosen && !seasons.value.some(season=>season.id===chosen?.id) ? chosen : null;
  selectedSeason.value=chosen?.id ?? seasons.value.find(season=>(season.season_number||0)>0)?.id ?? seasons.value[0]?.id ?? null;
}
async function openAssociatedItem(itemId:number){
  associating.value=false;
  await router.replace({name:"item-detail",params:{id:itemId},query:route.query.returnTo ? {returnTo:route.query.returnTo} : {}});
}
async function loadSeasons(append=false){
  const current = item.value;
  const controller = itemRequest;
  if(!current || !controller || (append && seasonsLoading.value)) return;
  seasonsLoading.value=true;seasonsError.value="";
  try{
    const rows=await items.list({parent_id:current.id,kind:"season",skip:append ? seasons.value.length : 0,limit:51},controller.signal);
    controller.signal.throwIfAborted();
    seasonsMore.value=rows.length>50;
    seasons.value=append ? [...seasons.value,...rows.slice(0,50)] : rows.slice(0,50);
    if(!append) await selectSeasonFromQuery(controller.signal);
  }catch(cause){if(!controller.signal.aborted) seasonsError.value=cause instanceof Error ? cause.message : t("items.loadFailed");}
  finally{if(itemRequest===controller)seasonsLoading.value=false;}
}
watch([()=>route.params.id,revision],async(_,__ ,onCleanup)=>{
  const controller=new AbortController();itemRequest=controller;onCleanup(()=>controller.abort());
  const changedItem=item.value?.id!==Number(route.params.id);
  loading.value=changedItem;error.value="";continuation.value=null;continuationError.value="";
  if(changedItem){editingSeason.value=false;editing.value=false;associating.value=false;selectedSeason.value=null;deepSeason.value=null;seasons.value=[];seasonsMore.value=false;}
  try{
    const result=await items.get(Number(route.params.id),controller.signal);controller.signal.throwIfAborted();item.value=result;
    if(result.kind==="series") await loadSeasons();
    if(result.kind==="series" || result.kind==="season") {
      try{const next=await items.continuation(result.id,"continue",controller.signal);controller.signal.throwIfAborted();continuation.value=next;}
      catch{if(!controller.signal.aborted) continuationError.value=t("items.continuationFailed");}
    }
  }catch{if(!controller.signal.aborted)error.value=t("items.loadFailed");}
  finally{if(!controller.signal.aborted)loading.value=false;}
},{immediate:true});
const liveChildren = ref(0);
const childrenBusy = ref(false);
useCatalogueRefresh(() => { if (!editing.value && !associating.value && hasChildren.value) liveChildren.value++; }, childrenBusy);
watch([()=>item.value?.id,childrenParent,page,revision,liveChildren],async(next,previous,onCleanup)=>{
  const background = previous.length > 0 && next[4] !== previous[4] && next.slice(0,4).every((v,i)=>v===previous[i]);
  const controller=new AbortController();childrenRequest=controller;onCleanup(()=>controller.abort());
  childrenError.value="";
  if(!hasChildren.value || (item.value?.kind!=="collection" && !childrenParent.value)){children.value=[];childrenBusy.value=false;childrenLoading.value=false;hasNext.value=false;return;}
  childrenBusy.value=true;
  childrenLoading.value=!background;
  try{
    const result=await items.list({...(item.value?.kind==="collection" ? {collection_id:item.value.id} : {parent_id:childrenParent.value ?? undefined,kind:"episode" as const}),skip:(page.value-1)*48,limit:49},controller.signal);
    controller.signal.throwIfAborted();hasNext.value=result.length>48;children.value=result.slice(0,48);
  }catch{if(!background && !controller.signal.aborted)childrenError.value=t("items.loadFailed");}
  finally{if(!controller.signal.aborted){childrenLoading.value=false;childrenBusy.value=false;}}
},{immediate:true});
watch(()=>route.query.season,async(_,__,onCleanup)=>{
  if(item.value?.kind!=="series")return;
  const controller=new AbortController();onCleanup(()=>controller.abort());
  try{await selectSeasonFromQuery(itemRequest ? AbortSignal.any([controller.signal,itemRequest.signal]) : controller.signal);}catch{ /* obsolete selection */ }
});
onUnmounted(()=>{itemRequest?.abort();childrenRequest?.abort();});
</script>

<template>
  <div class="min-h-screen bg-background">
    <MenuBar />
    <main id="main-content">
      <p v-if="loading" role="status" class="page-shell empty-state">{{ $t('common.loading') }}</p>
      <div v-else-if="error" role="alert" class="page-shell empty-state"><p class="mb-4 text-red-200">{{ error }}</p><button type="button" class="button-secondary" @click="revision++">{{ $t('common.retry') }}</button></div>
      <template v-else-if="item">
        <div class="relative overflow-hidden">
          <img v-if="backdrop" :src="backdrop" alt="" class="pointer-events-none absolute inset-0 size-full object-cover object-top opacity-20" />
          <div class="pointer-events-none absolute inset-0 bg-linear-to-t from-background via-background/60 to-transparent"></div>
          <div class="page-shell relative">
            <RouterLink :to="backLocation" class="mb-7 inline-flex items-center gap-2 text-sm text-muted hover:text-white">← {{ $t('common.back') }}</RouterLink>
            <div class="flex flex-col gap-8 md:flex-row">
              <div class="w-40 shrink-0 sm:w-48 md:w-56">
                <div class="group/poster relative block overflow-hidden rounded-sm bg-black" :class="item.kind === 'episode' ? 'aspect-video' : 'aspect-2/3'">
                  <img v-if="poster" :src="poster" :alt="item.title" width="480" height="720" class="size-full object-cover" />
                  <div v-else-if="covers.length" class="grid size-full gap-0.5" :class="covers.length>=4?'grid-cols-2 grid-rows-2':'grid-cols-1'">
                    <img v-for="(cover,index) in covers" :key="index" :src="cover" alt="" class="size-full min-h-0 object-cover" />
                  </div>
                  <PosterOverlay full-poster v-if="playable" :to="playLocation" :label="playLabel" />
                  <WatchedBadge v-if="item.watched" class="right-2" />
                </div>
              </div>
              <div class="min-w-0 flex-1 space-y-5">
                <p v-if="item.kind !== 'movie'" class="text-xs uppercase tracking-widest text-muted">{{ $t(`items.kind.${item.kind}`) }}<span v-if="item.kind==='episode'"> · {{ $t('items.episodeNumber',{season:item.season_number ?? '?',episode:item.episode_number ?? '?'}) }}</span></p>
                <header>
                  <h1 class="page-heading">{{ item.title }}</h1>
                  <p v-if="directors" class="mt-1 text-sm text-muted">{{ $t('metadata.directedBy', { names: directors }) }}</p>
                </header>
                <div class="flex flex-wrap items-center gap-3 text-sm text-muted">
                  <span v-if="item.age_rating" :title="ratingLabel" :aria-label="ratingLabel" class="rounded-sm border border-white/20 bg-black/50 px-1.5 py-0.5 text-xs font-semibold text-white">{{ item.age_rating }}</span>
                  <time v-if="item.kind==='episode' && item.release_date" :datetime="item.release_date">{{ formatReleaseDate(item.release_date,locale) }}</time>
                  <span v-else-if="item.year">{{ item.year }}</span>
                  <span v-if="runtime">{{ runtime }}</span>
                  <span v-if="item.tmdb_score" class="inline-flex items-center gap-1.5 whitespace-nowrap font-semibold text-white">
                    <img src="/tmdb-compact.svg" alt="TMDB" width="32" height="14" class="h-auto w-8" />
                    <span>{{ item.tmdb_score.toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) }}<span class="text-xs font-normal text-muted">/10</span></span>
                  </span>
                  <span v-if="genres">{{ genres }}</span>
                </div>
                <p v-if="item.tagline" class="text-base italic text-gray-300">{{ item.tagline }}</p>
                <div class="flex flex-wrap items-start gap-3">
                  <RouterLink v-if="playable" :to="playLocation" class="button-primary"><svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="currentColor"><path d="M9 5v14l11-7z"/></svg>{{ playLabel }}</RouterLink>
                  <TrailerButton v-if="item.trailer" :key="item.id" :trailer="item.trailer" :title="item.title" />
                  <WatchlistButton v-if="item.playable_file_id" :media-id="item.playable_file_id" :in-watchlist="item.in_watchlist" @updated="item.in_watchlist=$event" />
                  <WatchStateMenu direct :item-id="item.id" :kind="item.kind" :watched="item.watched" :state-revision="item.state_revision" @changed="revision++" />
                  <button v-if="isAdmin" type="button" class="button-icon" :aria-label="$t('metadata.edit')" :title="$t('metadata.edit')" @click="editing=true">
                    <svg aria-hidden="true" class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m15 5 4 4M4 20l4.5-1 11-11a2.8 2.8 0 0 0-4-4l-11 11L4 20Z" /></svg>
                  </button>
                  <ItemMetadataActions v-if="isAdmin && (item.kind!=='collection' || item.provider_ids?.tmdb)" :key="item.id" :item="item" @associate="associating=true" @queued="revision++" />
                </div>
                <p v-if="item.overview" class="max-w-3xl whitespace-pre-line text-sm leading-7 text-gray-300">{{ item.overview }}</p>
                <details v-if="playableFileId" class="max-w-2xl" @toggle="tracksRequested ||= ($event.currentTarget as HTMLDetailsElement).open">
                  <summary class="w-fit cursor-pointer rounded-sm py-2 text-sm text-muted hover:text-white">{{ $t('items.playbackOptions') }}</summary>
                  <PlaybackTrackOptions v-if="trackFile" v-model="tracks" :file="trackFile" />
                  <p v-else-if="tracksError" role="alert" class="text-sm text-red-200">
                    {{ $t('mediaDetail.loadFailed') }}
                    <button type="button" class="ml-2 underline" @click="tracksRetry++">{{ $t('common.retry') }}</button>
                  </p>
                  <p v-else role="status" class="text-sm text-muted">{{ $t('common.loading') }}</p>
                </details>
                <p v-if="continuationError" role="alert" class="text-sm text-red-200">{{ continuationError }}</p>
                <p v-else-if="continuation && continuation.status!=='ready'" class="text-sm text-muted">{{ $t(`items.continuation.${continuation.status}`) }}<span v-if="continuation.item"> · {{ continuation.item.title }}</span></p>
                <p v-else-if="item.availability!=='available' && !playable" class="text-sm text-muted">{{ $t(`items.availability.${item.availability}`) }}</p>
                <p v-if="item.multi_episode_file" class="max-w-2xl text-xs leading-5 text-muted">{{ $t('items.multiEpisode') }}</p>
                <div class="flex flex-wrap gap-5 text-sm text-primary-300"><RouterLink v-if="item.series_id && item.series_id!==item.id" :to="`/items/${item.series_id}`">{{ $t('items.viewSeries') }}</RouterLink><RouterLink v-for="collection in item.collections" :key="collection.id ?? collection.title" class="hover:underline" :to="{path:'/items/'+collection.id,query:{returnTo:route.fullPath}}">{{ collection.title }}</RouterLink></div>
              </div>
            </div>
          </div>
        </div>
        <section v-if="hasChildren" class="page-shell pt-0">
          <h2 class="mb-5 text-xl font-semibold">{{ $t(item.kind==='collection' ? 'items.collectionTitles' : 'items.episodes') }}</h2>
          <nav v-if="item.kind==='series'" class="mb-6 flex flex-wrap items-center gap-2" :aria-label="$t('items.seasons')">
            <RouterLink v-for="season in displaySeasons" :key="season.id" :to="{query:{...route.query,season:String(season.id),page:undefined}}" class="rounded-sm px-4 py-2 text-sm" :class="selectedSeason===season.id ? 'bg-white/10 text-white' : 'text-muted hover:text-white'" :aria-current="selectedSeason===season.id ? 'page' : undefined">{{ season.title || $t('items.seasonNumber',{number:season.season_number}) }}</RouterLink>
            <button v-if="seasonsMore" type="button" :disabled="seasonsLoading" class="button-secondary" @click="loadSeasons(true)">{{ $t('items.moreSeasons') }}</button>
            <button v-if="isAdmin && activeSeason" type="button" class="button-icon" :aria-label="$t('metadata.editTitle',{title:activeSeason.title})" :title="$t('metadata.editTitle',{title:activeSeason.title})" @click="editingSeason=true">
              <svg class="size-5" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" viewBox="0 0 24 24"><path d="M4 16 17 3l4 4L8 20l-5 1zM14 6l4 4"/></svg>
            </button>
            <ItemMetadataActions v-if="isAdmin && activeSeason" :key="activeSeason.id" :item="activeSeason" @queued="revision++" />
          </nav>
          <p v-if="seasonsError || childrenError" role="alert" class="form-error">{{ seasonsError || childrenError }}<button type="button" class="ml-3 underline" @click="revision++">{{ $t('common.retry') }}</button></p>
          <p v-else-if="childrenLoading" role="status" class="empty-state">{{ $t('common.loading') }}</p>
          <div v-else-if="children.length" class="grid grid-cols-2 gap-x-4 gap-y-8 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-6"><ItemCardView v-for="child in children" :key="child.id" :item="child" :show-kind="item.kind==='collection'" :return-to="route.fullPath" @changed="revision++" /></div>
          <p v-else class="empty-state">{{ $t(item.hierarchy_complete ? 'items.noChildren' : 'items.hierarchyPending') }}</p>
          <nav v-if="page>1 || hasNext" class="mt-8 flex justify-between gap-4" :aria-label="$t('library.pagination')"><RouterLink v-if="page>1" :to="{query:{...route.query,page:String(page-1)}}" class="button-secondary">← {{ $t('common.previous') }}</RouterLink><span v-else></span><RouterLink v-if="hasNext" :to="{query:{...route.query,page:String(page+1)}}" class="button-secondary">{{ $t('common.next') }} →</RouterLink></nav>
        </section>
        <ItemCredits v-if="item.credits.length" :key="item.id" :credits="item.credits" />

      </template>
    </main>
    <MetadataEditor v-if="editingSeason && isAdmin && activeSeason" :key="'season-'+activeSeason.id" :item-id="activeSeason.id" :poster="items.artworkUrl(activeSeason.poster_url)" @close="editingSeason=false" @saved="revision++"/>
    <MetadataEditor v-if="editing && isAdmin && item" :key="item.id" :item-id="item.id" :poster="poster" :backdrop="backdrop" @associate="editing=false;associating=true" @close="editing=false" @saved="revision++" />
    <MetadataEditor v-if="associating && isAdmin && item" :key="`association-${item.id}`" :item-id="item.id" association @close="associating=false" @saved="revision++" @associated="openAssociatedItem" />
  </div>
</template>
