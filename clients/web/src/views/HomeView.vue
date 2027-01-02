<script setup lang="ts">
import { computed, watchPostEffect } from "vue";
import { useI18n } from "vue-i18n";
import type { HomepageRow } from "@/api/client";
import ActivityTasks from "@/components/ActivityTasks.vue";
import FollowedTitleCard from "@/components/FollowedTitleCard.vue";
import HorizontalRow from "@/components/HorizontalRow.vue";
import LoadingSkeleton from "@/components/LoadingSkeleton.vue";
import MediaList from "@/components/MediaList.vue";
import { runningTasks } from "@/composables/useActivity";
import { rowDestination } from "@/composables/useCatalogueFilters";
import { useHomeRows } from "@/composables/useHomeRows";
import { provideSeriesStatuses } from "@/composables/useSeriesStatuses";
import { useUser } from "@/composables/useUser";
import MediaRow from "../components/MediaRow.vue";
import MenuBar from "../components/MenuBar.vue";

provideSeriesStatuses();
const { t } = useI18n();

const { isAdmin } = useUser();
const scanning = computed(() => runningTasks.value?.some(task => task.id.startsWith("scan_library_")));
const { rows, followed, watchlistItems, continueWatchingItems, loading, error, loadRows } = useHomeRows();

if (window.ferelixDesktop) {
  watchPostEffect(() => {
    if (!loading.value && document.getElementById("launch")) document.dispatchEvent(new Event("ferelix:ready"));
  });
}

function getDisplayName(row: HomepageRow): string {
  if (row.name === "Recently Released in %LIBRARY_NAME%") {
    return t("recommendationRows.recentlyReleasedIn", { library_name: row.library_name });
  }
  // Use display_name from API (already processed - replaces {library_name} if present)
  // Handle special recommendation rows with internationalization
  // Check if it's a "Recently Added" row (name starts with "Recently Added")
  if (row.name.startsWith("Recently Added")) {
    // For special "Recently Added" rows, use i18n
    if (row.library_name && row.display_name.includes(row.library_name)) {
      return t("recommendationRows.recentlyAddedIn", { library_name: row.library_name });
    }
    return t("recommendationRows.recentlyAdded");
  }

  return row.display_name;
}

</script>

<template>
  <div class="home-view min-h-screen bg-background">
    <MenuBar />

    <main id="main-content" class="page-shell">
      <h1 class="sr-only">{{ $t('common.homepage') }}</h1>
      <MediaRow
        v-if="continueWatchingItems.length > 0"
        :display-name="$t('home.continueWatching')"
        resume-row :items="continueWatchingItems" @changed="loadRows"
      />
      <HorizontalRow v-if="watchlistItems.length || followed.length" title-to="/watchlist"
        :display-name="$t('watchlist.title')" :count="watchlistItems.length + followed.length">
        <FollowedTitleCard v-for="title in followed" :key="title.kind + title.tmdb_id" :title="title"
          class="poster-tile" @changed="loadRows()" />
        <MediaList v-if="watchlistItems.length" horizontal :items="watchlistItems" @changed="loadRows()" />
      </HorizontalRow>
      <LoadingSkeleton v-if="loading" layout="rows" />

      <div v-else-if="error" role="alert" class="text-center py-12">
        <p class="text-red-400 mb-4">{{ error }}</p>
        <button
          type="button"
          @click="loadRows()"
          class="px-4 py-2 text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 rounded-md"
        >
          {{ $t('common.retry') }}
        </button>
      </div>

      <div v-else>
        <div v-if="rows.length === 0 && continueWatchingItems.length === 0 && watchlistItems.length === 0 && !followed.length" class="text-center text-gray-400 py-12">
          <section v-if="isAdmin" class="surface-panel mx-auto max-w-xl space-y-5 p-7">
            <h2 class="text-2xl font-semibold text-white">{{ t(scanning ? "home.scanning" : "home.start") }}</h2>
            <ActivityTasks v-if="scanning" />
            <p v-else>{{ t("home.startHelp") }}</p>
            <div class="flex flex-wrap justify-center gap-3">
              <RouterLink class="button-primary" to="/dashboard/libraries#create">{{ t("libraries.add") }}</RouterLink>
              <RouterLink class="button-secondary" to="/dashboard/users#create">{{ t("users.create") }}</RouterLink>
              <RouterLink class="button-secondary" to="/tv">{{ t("home.tv") }}</RouterLink>
              <RouterLink class="button-secondary" to="/dashboard/onboarding">{{ t("onboarding.reopen") }}</RouterLink>
            </div>
          </section>
          <p v-else>{{ t("home.readerEmpty") }}</p>
        </div>
        <div v-else>
          <MediaRow
            v-for="row in rows"
            :key="`${row.playlist_id}-${row.library_id}`"
            :display-name="getDisplayName(row)" :title-to="rowDestination(row)"
            :items="row.items"
            :source-library-id="row.library_id" @changed="loadRows"
          />
        </div>
      </div>
    </main>
  </div>
</template>
