<script setup lang="ts">
import { onMounted, onUnmounted, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import ToastViewport from "@/components/ToastViewport.vue";
import { useActivityConnection } from "@/composables/useActivity";
import { useUser } from "@/composables/useUser";
import {accounts,account as activeGrant, observeAccounts,selected} from "@/services/accounts";
import { SESSION_EXPIRED_EVENT, safeReturnTo } from "@/services/authNavigation";
import { runtime } from "./tv/runtime";

const { locale } = useI18n();
watch(locale, language => { document.documentElement.lang = language; }, { immediate: true });
const { loadUser, clearUser, user: account } = useUser();
const tv=!!runtime;
if (!tv) useActivityConnection(account);
const router = useRouter();
const route = useRoute();
function handleSessionExpired() {
  clearUser();
  if(tv) return;
  if(accounts().length===1 && route.name!=="login" && route.name!=="setup") {
    location.replace("/");
    return;
  }
  if (route.name !== "login" && route.name !== "setup") {
    void router.replace({ name: accounts().length?"accounts":"login", query: { reason: "expired", redirect: safeReturnTo(route.fullPath) } });
  }
}
onUnmounted(observeAccounts(()=>{
  if(selected() && !activeGrant() && !runtime?.native) location.replace(tv ? "/?mode=tv" : "/");
}));
window.addEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired);
onUnmounted(() => window.removeEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired));

// Load user information on app start if authenticated
onMounted(async () => {
  if(tv) return;
  const user = await loadUser();
  if (user?.language) {
    locale.value = user.language;
  }
});
</script>

<template>

  <div :class="tv ? undefined : 'min-h-screen bg-background'">
    <a v-if="!tv && $route.name !== 'player'" href="#main-content" class="skip-link">{{ $t('common.skipToContent') }}</a>
    <!-- Keep the fullscreen container mounted as PlayerView replaces each episode. -->
    <router-view :key="tv ? 'tv' : $route.name === 'player' ? 'player' : $route.path" />
    <ToastViewport v-if="!tv" />
  </div>
</template>
