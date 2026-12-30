<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import type { Library } from "@/api/client";
import AdminIcon from "@/components/AdminIcon.vue";
import AnnouncementPanel from "@/components/AnnouncementPanel.vue";
import InboxPanel from "@/components/InboxPanel.vue";
import Notices from "@/components/Notices.vue";

import { activityStatus, serverBuild } from "@/composables/useActivity";
import { buildInfo } from "@/services/buildInfo";
import DetectionPanel from "../components/DetectionPanel.vue";
import JobsPanel from "../components/JobsPanel.vue";
import LibraryList from "../components/LibraryList.vue";
import MenuBar from "../components/MenuBar.vue";
import ServerLogsPanel from "../components/ServerLogsPanel.vue";
import SettingsPanel from "../components/SettingsPanel.vue";
import StreamsPanel from "../components/StreamsPanel.vue";
import UserManagementPanel from "../components/UserManagementPanel.vue";

const build = computed(() => {
    const server = serverBuild.value;
    return server ? buildInfo(server.revision, server.ref, server.repository) : null;
});
const menuLibraries = ref<Library[]>();
const route = useRoute();
const router = useRouter();
const sectionIds = ["dashboard", "issues", "announcements", "libraries", "jobs", "logs", "users", "settings", "playback", "transcoding", "segments"] as const;
type DashboardSection = (typeof sectionIds)[number];

const groups = [
    { title: "admin.server", sections: ["dashboard", "issues", "announcements", "libraries", "users"] },
    { title: "admin.activity", sections: ["jobs", "logs"] },
    { title: "dashboard.settings", sections: ["settings", "playback", "transcoding", "segments"] },
] as const;
const activeSection = computed<DashboardSection>(() => {
    const section = route.params.section;
    const sectionId = Array.isArray(section) ? section[0] : section;
    if (!sectionId) return "dashboard";
    return sectionIds.includes(sectionId as DashboardSection) ? (sectionId as DashboardSection) : "dashboard";
});

const sectionPath = (section: DashboardSection) => (section === "dashboard" ? "/dashboard" : `/dashboard/${section}`);

watch(
    () => route.params.section,
    (section) => {
        const sectionId = Array.isArray(section) ? section[0] : section;
        if (sectionId && !sectionIds.includes(sectionId as DashboardSection)) {
            router.replace("/dashboard");
        }
    },
    { immediate: true },
);
</script>

<template>
    <div class="dashboard min-h-screen bg-background">
        <MenuBar hide-notices :menu-libraries="menuLibraries" />
        <div class="lg:grid lg:grid-cols-[minmax(230px,1fr)_min(1600px,100%_-_230px)_minmax(0,1fr)]">
            <aside class="border-b border-outline lg:col-start-1 lg:row-start-1 lg:w-[230px] lg:justify-self-start lg:bg-[#0e1219] lg:border-b-0 lg:border-r">
                <nav
                    class="ferelix-hide-scrollbar flex gap-2 overflow-auto p-3 lg:sticky lg:top-[var(--catalogue-header,4.5625rem)] lg:h-[calc(100dvh-var(--catalogue-header,4.5625rem))] lg:flex-col lg:gap-7 lg:px-3.5 lg:pt-[52px] lg:pb-6"
                    :aria-label="$t('dashboard.title')"
                >
                    <div v-for="group in groups" :key="group.title" class="flex shrink-0 gap-0.5 lg:flex-col">
                        <h2
                            class="hidden px-3.5 pb-2 text-[#8291a7] text-[11px] font-semibold uppercase tracking-widest lg:block"
                        >
                            {{ $t(group.title) }}
                        </h2>
                        <RouterLink
                            v-for="section in group.sections"
                            :key="section"
                            :to="sectionPath(section)"
                            class="flex items-center gap-3 rounded-lg px-3 py-3 text-sm font-medium transition-colors"
                            :class="
                                activeSection === section
                                    ? 'bg-[#14294a] text-[#83b6ff]'
                                    : 'text-muted hover:bg-white/5 hover:text-white'
                            "
                            :aria-current="activeSection === section ? 'page' : undefined"
                        >
                            <AdminIcon :name="section" class="size-4.5" />
                            {{
                                $t(
                                    group.title === "dashboard.settings"
                                        ? "admin." + section
                                        : section === "dashboard"
                                          ? "dashboard.title"
                                          : "dashboard." + section,
                                )
                            }}
                        </RouterLink>
                    </div>
                    <div v-if="build" class="mt-auto hidden shrink-0 border-t border-outline px-0.5 pt-5 text-[11px] leading-4 text-muted lg:block">
                        <a :href="build.repositoryUrl" :title="build.name" target="_blank" rel="noopener noreferrer"
                            class="group relative flex items-center gap-1.5 pl-10 text-xs leading-4 font-semibold text-slate-300 hover:text-white">
                            <AdminIcon name="server" class="absolute top-0 left-0 size-8" />
                            <span class="group-hover:underline">Ferelix</span>
                            <span class="rounded bg-white/10 px-1.5 text-[10px] font-medium leading-4 text-muted">{{ build.channel }}</span>
                        </a>
                        <a :href="build.url" :title="build.revision" target="_blank" rel="noopener noreferrer"
                            class="ml-10 block truncate hover:text-white hover:underline">{{ build.label }}</a>
                    </div>
                </nav>
            </aside>
            <main id="main-content" class="min-w-0 px-3 py-8 sm:p-8 lg:col-start-2 lg:row-start-1 lg:px-12 lg:py-10">
                <Notices inline />
                <template v-if="activeSection === 'dashboard'"><StreamsPanel>
                    <template #status>
                        <span role="status" class="inline-flex items-center gap-2 text-sm text-muted">
                            <span class="size-2 rounded-full" :class="activityStatus === 'online' ? 'bg-emerald-400' : 'bg-amber-400'"></span>
                            {{ $t('dashboard.' + activityStatus) }}
                        </span>
                    </template>
                    <InboxPanel compact />
                </StreamsPanel></template>
                <InboxPanel v-else-if="activeSection === 'issues'" />
                <AnnouncementPanel v-else-if="activeSection === 'announcements'" />
                <LibraryList :create-on-open="route.hash === '#create'" v-else-if="activeSection === 'libraries'" @libraries-change="menuLibraries = $event" />
                <JobsPanel v-else-if="activeSection === 'jobs'" />
                <ServerLogsPanel v-else-if="activeSection === 'logs'" />
                <UserManagementPanel :create-on-open="route.hash === '#create'" v-else-if="activeSection === 'users'" />
                <DetectionPanel v-else-if="activeSection === 'segments'" />
                <SettingsPanel v-else :key="activeSection" :section="activeSection" :target="route.hash" />
            </main>
        </div>
    </div>
</template>

<style scoped>
.dashboard :deep(.page-heading) {
    font-size: clamp(1.5rem, 3vw, 1.875rem);
    letter-spacing: -0.035em;
}
.dashboard :deep(.library-list .button-icon),
.dashboard :deep(.streams-refresh) {
    height: 34px;
    width: 34px;
    background: transparent;
    border: 0;
    color: var(--color-muted);
}
.dashboard :deep(.library-list .button-icon:hover),
.dashboard :deep(.streams-refresh:hover) {
    background: #ffffff0b;
    color: white;
}
.dashboard :deep(.surface-panel) {
    border-radius: var(--ui-radius);
}
.dashboard :deep(select:not([multiple])) {
    appearance: none;
    padding-right: 2.4rem;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='none' stroke='%23bbc6d6' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m4 6 4 4 4-4'/%3E%3C/svg%3E");
    background-repeat: no-repeat;
    background-size: 16px;
    background-position: right 12px center;
}
</style>
