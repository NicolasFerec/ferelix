<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { desktop } from "./services/desktop";
import { broadcastQuestion, question, readAnnouncement, readBroadcast } from "./services/lanDiscovery";
import { origin } from "./services/serverAddress";

const { t } = useI18n();
const input = ref("");
const servers = ref<string[]>([]);
const busy = ref(false);
const error = ref(false);
const searching = ref(false);

async function scan() {
  if (!desktop || searching.value || busy.value) return;
  searching.value = true;
  try {
    const { nonce, packet } = broadcastQuestion();
    const id = crypto.getRandomValues(new Uint16Array(1))[0];
    const responses = await desktop.discover(packet, question(id));
    servers.value = [...new Set(responses.flatMap(({ bytes, address }) => {
      const sender = new Uint8Array(address.split(".").map(Number));
      return [...readBroadcast(bytes, nonce, sender), ...readAnnouncement(bytes, id, sender)].map(s => s.url);
    }))];
  } catch {
    // Network discovery can be blocked even when a typed address works.
    servers.value = [];
  } finally {
    searching.value = false;
  }
}

async function connect(value: string) {
  if (!desktop || busy.value) return;
  input.value = value;
  busy.value = true;
  error.value = false;
  try {
    await desktop.connect(origin(value));
    location.replace("/");
  } catch {
    error.value = true;
    busy.value = false;
  }
}
onMounted(scan);
</script>

<template>
  <main class="auth-layout grid min-h-dvh place-items-center p-6">
    <form class="surface-panel grid w-full min-w-0 max-w-lg gap-7 p-7 sm:p-10" :aria-busy="busy" @submit.prevent="connect(input)">
      <header>
        <img src="/assets/brand/ferelix-wordmark.svg" alt="Ferelix" width="156" height="50" class="mb-6" />
        <h1 class="text-3xl font-semibold tracking-tight">{{ t('desktop.title') }}</h1>
        <p class="mt-3 text-sm leading-6 text-muted">{{ t('desktop.help') }}</p>
      </header>
      <section class="grid min-w-0 gap-2" aria-labelledby="nearby">
        <div class="flex flex-wrap items-center justify-between gap-x-3">
          <h2 id="nearby" class="field-label">{{ t('desktop.nearby') }}</h2>
          <button type="button" class="min-h-11 text-sm text-primary-300 disabled:text-muted" :disabled="searching || busy" @click="scan">
            {{ t(searching ? 'desktop.searching' : 'desktop.scan') }}
          </button>
        </div>
        <p v-if="!searching && !servers.length" role="status" class="text-sm text-muted">{{ t('desktop.empty') }}</p>
        <button v-for="url in servers" :key="url" type="button" class="button-secondary min-w-0 text-left" :disabled="busy" @click="connect(url)">
          <span class="grow [overflow-wrap:anywhere]">{{ url }}</span>
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" aria-hidden="true" class="shrink-0"><path d="m6 3 5 5-5 5" /></svg>
        </button>
      </section>
      <div class="grid min-w-0 gap-4 border-t border-outline pt-6">
        <label class="field-label space-y-2">
          <span class="block">{{ t('desktop.address') }}</span>
          <input v-model="input" class="field-input" :readonly="busy" required inputmode="url" :spellcheck="false"
            placeholder="https://ferelix.example.com" @input="error = false" />
        </label>
        <p v-if="error" class="form-error" role="alert">{{ t('desktop.failed') }}</p>
        <button type="submit" class="button-primary" :disabled="busy">{{ t(busy ? 'desktop.checking' : 'desktop.connect') }}</button>
      </div>
    </form>
  </main>
</template>
