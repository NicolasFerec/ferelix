import { createMemoryHistory, createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";
import { auth, isAuthenticated } from "@/api/client";
import { registerPlayerPreload } from "@/composables/usePlaybackPreload";
import { accounts, MAX_ACCOUNTS } from "@/services/accounts";
import { runtime } from "../tv/runtime";

// Keep the widget independent of the dashboard and desktop-only dependencies.
const views = import.meta.env.VITE_WIDGET
    ? undefined
    : {
          AccountsView: () => import("../views/AccountsView.vue"),
          DashboardView: () => import("../views/DashboardView.vue"),
          DevicesView: () => import("../views/DevicesView.vue"),
          DiscoveryView: () => import("../views/DiscoveryView.vue"),
          HomeView: () => import("../views/HomeView.vue"),
          ItemDetailView: () => import("../views/ItemDetailView.vue"),
          LibrariesView: () => import("../views/LibrariesView.vue"),
          LibraryView: () => import("../views/LibraryView.vue"),
          LoginView: () => import("../views/LoginView.vue"),
          MediaDetailView: () => import("../views/MediaDetailView.vue"),
          OnboardingView: () => import("../views/OnboardingView.vue"),
          PersonView: () => import("../views/PersonView.vue"),
          PlayerView: () => import("../views/PlayerView.vue"),
          ProfileView: () => import("../views/ProfileView.vue"),
          RemoteDetailView: () => import("../views/RemoteDetailView.vue"),
          SetupView: () => import("../views/SetupView.vue"),
          TvPairingView: () => import("../views/TvPairingView.vue"),
          UserSettingsView: () => import("../views/UserSettingsView.vue"),
      };
if (views && !runtime) registerPlayerPreload(() => void views.PlayerView().catch(() => {}));
const tvLayout = () => import("../tv/TvLayout.vue");
const screen = (name: keyof NonNullable<typeof views>) => (runtime || !views ? tvLayout : views[name]);
const routes: RouteRecordRaw[] = [
    { path: "/accounts", name: "accounts", component: screen("AccountsView") },
    { path: "/devices", name: "devices", component: screen("DevicesView") },
    {
        path: "/seasons/:id/episodes/:number",
        name: "remote-episode",
        component: screen("ItemDetailView"),
    },
    { path: "/items/:id", name: "item-detail", component: screen("ItemDetailView") },
    { path: "/libraries", name: "libraries", component: screen("LibrariesView") },
    { path: "/search", name: "search", component: screen("DiscoveryView") },
    { path: "/watchlist", name: "watchlist", component: screen("DiscoveryView") },
    {
        path: "/",
        name: "home",
        component: screen("HomeView"),
    },
    {
        path: "/media/:id",
        name: "media-detail",
        component: screen("MediaDetailView"),
        props: !runtime,
    },
    {
        path: "/play/:id",
        name: "player",
        component: screen("PlayerView"),
        props: !runtime,
    },
    {
        path: "/library/:id",
        name: "library",
        component: screen("LibraryView"),
        props: !runtime,
    },
    {
        path: "/login",
        name: "login",
        component: screen("LoginView"),
    },
    {
        path: "/setup",
        name: "setup",
        component: screen("SetupView"),
    },
    { path: "/tv", name: "tv", component: screen("TvPairingView") },
    { path: "/profile", name: "profile", component: screen("ProfileView") },
    {
        path: "/discovery/:kind(movie|series)/:id([1-9][0-9]*)",
        name: "remote-detail",
        component: screen("RemoteDetailView"),
    },
    { path: "/people/:id", name: "person", component: screen("PersonView") },
    {
        path: "/settings",
        name: "settings",
        component: screen("UserSettingsView"),
    },
    {
        path: "/dashboard/onboarding",
        name: "onboarding",
        component: screen("OnboardingView"),
    },
    {
        path: "/dashboard/:section?",
        name: "dashboard",
        component: screen("DashboardView"),
    },
];

const router = createRouter({
    history: runtime ? createMemoryHistory() : createWebHistory(),
    routes,
    scrollBehavior: (_to, _from, savedPosition) => savedPosition || { top: 0 },
});

// Global navigation guard for authentication and admin routes
router.beforeEach(async (to) => {
    if (runtime?.native) return;
    if (window.ferelixDesktop && (to.path.startsWith("/dashboard") || to.name === "setup" || to.query.mode === "tv"))
        return "/";
    if (to.path === "/" && to.query.mode === "tv") {
        location.replace("/?mode=tv");
        return false;
    }
    if (to.name === "login" && accounts().length >= MAX_ACCOUNTS) {
        return { name: "accounts", query: to.query };
    }
    const publicPages = ["/login", "/setup", "/accounts"];
    const authRequired = !publicPages.includes(to.path);
    const isAdminPage = to.path === "/dashboard" || to.path.startsWith("/dashboard/");

    // Check authentication
    if (authRequired && !isAuthenticated()) {
        return { name: accounts().length ? "accounts" : "login", query: { redirect: to.fullPath } };
    }

    // Check admin access for admin-only pages
    if (isAdminPage) {
        try {
            const user = await auth.getCurrentUser();
            if (!user?.is_admin) {
                return "/";
            }
        } catch (error) {
            console.error("Failed to check admin status:", error);
            return isAuthenticated() ? "/" : { name: "login", query: { redirect: to.fullPath } };
        }
    }
});

export default router;
