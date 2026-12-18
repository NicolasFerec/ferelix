<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { tvPairing } from "@/api/client";
import MenuBar from "@/components/MenuBar.vue";
import {account} from "@/services/accounts";

const { t } = useI18n();
const route = useRoute();
const code = ref(String(route.query.code ?? ""));
const preview = ref("");
const devices = ref<Awaited<ReturnType<typeof tvPairing.devices>>>([]);
const busy = ref(false);
const message = ref("");

async function run(action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  message.value = "";
  try {
    await action();
    devices.value = await tvPairing.devices();
  } catch {
    message.value = t("tv.error");
    preview.value = "";
  } finally {
    busy.value = false;
  }
}

function revoke(device: {name: string; id: string}) {
  if (confirm(t("accounts.confirm", {name: device.name}))) void run(() => tvPairing.revoke(device.id));
}

async function submit() {
  const value = code.value.trim().toUpperCase();
  if (!preview.value) {
    preview.value = await tvPairing.preview(value);
    return;
  }
  await tvPairing.approve(value);
  code.value = preview.value = "";
  message.value = t("tv.done");
}
onMounted(() => run(async () => { if (code.value) await submit(); }));
</script>

<template>
  <MenuBar />
  <main class="mx-auto max-w-xl px-6 py-12">
    <h1 class="text-3xl font-semibold">{{ t("accounts.pair") }}</h1>
    <p class="mt-4">{{ t("accounts.approve") }} · {{ account()?.user.username }}</p>
    <RouterLink class="text-primary-300" :to="{ name:'accounts',query:{redirect:route.fullPath} }">{{ t("accounts.switch") }}</RouterLink>
    <form class="my-8 grid gap-4 rounded-lg bg-surface p-6" @submit.prevent="run(submit)">
      <label for="tv-code">{{ t("tv.code") }}</label>
      <input id="tv-code" v-model="code" maxlength="8" required pattern="[a-zA-Z2-9]{8}" :disabled="busy"
        class="rounded-lg border border-outline bg-background p-3 font-mono text-2xl uppercase tracking-widest" @input="preview = ''" />
      <p v-if="preview">{{ t("tv.confirm", { name: preview }) }}</p>
      <button type="submit" class="button-primary" :disabled="busy">{{ t(preview ? "tv.approve" : "tv.preview") }}</button>
      <p role="status">{{ message }}</p>
    </form>
    <h2 class="mb-3 text-xl font-semibold">{{ t("tv.devices") }}</h2>
    <div v-for="device in devices" :key="device.id" class="flex items-center justify-between border-t border-outline py-3">
      {{ device.name }}
      <button type="button" class="button-secondary" :disabled="busy" @click="revoke(device)">{{ t("tv.revoke") }}</button>
    </div>
  </main>
</template>
