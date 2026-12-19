<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { auth, client } from "@/api/client";
import type { components } from "@/api/types";
import MenuBar from "@/components/MenuBar.vue";
import { viewer } from "@/services/accounts";

type Device = components["schemas"]["ConnectedDevice"];
const { t,locale } = useI18n();
const devices = ref<Device[]>([]);
const error = ref("");
const target = ref<Device>();
const secret = ref("");
const busy = ref(false);
async function load() {
  const {data} = await client.GET("/api/v1/auth/devices");
  if (!data) throw new Error();
  devices.value = data;
}
onMounted(() => load().catch(() => {error.value=t("auth.unavailable");}));
async function remove(device:Device) {
  if (!target.value && !confirm(t("accounts.confirm",{name:device.name}))) return;
  busy.value = true;
  error.value = "";
  try {
    if (device.current) { await auth.logout(); location.replace("/"); return; }
    if(viewer() && !target.value){target.value=device;return;}
    const password=secret.value;
    secret.value="";
    target.value=undefined;
    const {response} = await client.DELETE("/api/v1/auth/devices/{device_id}",{
      params:{path:{device_id:device.id}},body:password ? {password} : undefined
    });
    if (!response.ok) { error.value=t(response.status===403 ? "login.failed" : "auth.unavailable"); return; }
    await load();
  } catch {error.value=t("auth.unavailable");}
  finally {busy.value=false;}
}
</script>

<template>
  <MenuBar />
  <main id="main-content" class="page-shell max-w-3xl">
    <h1 class="page-heading mb-8">{{ $t('accounts.devices') }}</h1>
    <form v-if="target" class="mb-5 flex flex-wrap items-center gap-3" @submit.prevent="remove(target)">
      <label>{{ $t('accounts.password') }} · {{ target.name }}
        <input v-model="secret" class="field-input" type="password" autocomplete="current-password" required />
      </label>
      <button type="submit" class="button-primary">{{ $t('accounts.remove') }}</button>
      <button type="button" class="button-secondary" @click="target=undefined;secret=''">{{ $t('common.cancel') }}</button>
    </form>
    <p v-if="error" class="form-error" role="alert">{{ error }}</p>
    <div class="surface-panel divide-y divide-outline px-5">
      <article v-for="device in devices" :key="device.id" class="flex flex-wrap items-center justify-between gap-4 py-6">
        <div>
          <p class="text-xs font-semibold uppercase tracking-wide text-primary-300">{{ device.device_type === 'web' ? 'Web' : device.device_type === 'android' ? 'Android' : 'Android TV' }}</p>
          <h2 class="my-1 text-lg font-semibold">{{ device.name }}</h2>
          <p class="text-sm text-muted">{{ device.current ? $t('accounts.here') : $t('accounts.seen',{date:new Date(device.last_seen_at).toLocaleString(locale)}) }}</p>
        </div>
        <button type="button" class="button-secondary" :disabled="busy || !!target" @click="remove(device)">{{ $t('accounts.remove') }}</button>
      </article>
    </div>
  </main>
</template>
