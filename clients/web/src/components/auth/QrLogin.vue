<script setup lang="ts">
import QrcodeVue from "qrcode.vue";
import { onMounted, onUnmounted, ref } from "vue";
import { acceptAccount, publicClient } from "@/api/client";
import { installation } from "@/services/accounts";

const props = defineProps<{destination:string;busy:boolean}>();
defineEmits<{ retry: [] }>();
const code = ref("");
const failed = ref(false);
const controller = new AbortController();
const signal = controller.signal;
let ticket: { code: string; secret: string } | undefined;
onUnmounted(() => {
  controller.abort();
  if (ticket) void publicClient.POST("/api/v1/auth/pairing/cancel", { body: ticket }).catch(() => {});
});
const origin = ref(location.origin);
onMounted(async () => {
  try {
    if (window.ferelixDesktop) origin.value = (await window.ferelixDesktop.info()).server;
    if (signal.aborted) return;
    const device = installation();
    const {data} = await publicClient.POST("/api/v1/auth/pairing/start",{signal,body:{...device,name:device.device_info}});
    if (!data) throw new Error();
    ticket = { code: data.code, secret: data.secret };
    code.value = data.code;
    while (!signal.aborted) {
      await new Promise(resolve => setTimeout(resolve,2000));
      if (props.busy || signal.aborted) continue;
      const result = await publicClient.POST("/api/v1/auth/pairing/poll",{signal,body:{code:data.code,secret:data.secret}});
      if (!result.response.ok) throw new Error();
      if (result.data && !signal.aborted) {
        if (props.busy) throw new Error();
        await acceptAccount(result.data);
        location.replace(props.destination);
        return;
      }
    }
  } catch { failed.value = true; }
});
</script>

<template>
  <div class="space-y-4 text-center">
    <template v-if="failed">
      <p role="alert">{{ $t('tv.error') }}</p>
      <button type="button" class="button-secondary" @click="$emit('retry')">{{ $t('common.retry') }}</button>
    </template>
    <template v-else-if="code">
      <QrcodeVue :value="`${origin}/tv?code=${code}`" :size="200" class="mx-auto rounded-xl bg-white p-3" />
      <p>{{ $t('accounts.scan') }}</p>
      <strong class="text-2xl tracking-widest">{{ code }}</strong>
    </template>
    <p v-else>{{ $t('common.loading') }}</p>
  </div>
</template>
