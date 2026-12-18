<script setup lang="ts">
import { onUnmounted, ref } from "vue";
import { autoKey, automatic, observeAccounts } from "@/services/accounts";

defineProps<{ compact?: boolean }>();
const enabled = ref(automatic());
onUnmounted(observeAccounts(() => { enabled.value = automatic(); }));
function save() { localStorage.setItem(autoKey, enabled.value ? "1" : "0"); }
</script>

<template>
  <label class="inline-flex cursor-pointer items-center gap-2 text-left sm:gap-3" :title="$t('accounts.autoHelp')">
    <span>{{ $t("accounts.auto") }}<small v-if="!compact" class="mt-1 block text-muted">{{ $t("accounts.autoHelp") }}</small></span>
    <input v-model="enabled" type="checkbox" class="peer sr-only" @change="save" />
    <span aria-hidden="true" class="relative h-5 w-9 rounded-full bg-slate-600 transition peer-checked:bg-primary-500 peer-focus-visible:ring-2 after:absolute after:top-1 after:left-1 after:size-3 after:rounded-full after:bg-white after:transition-transform peer-checked:after:translate-x-4"></span>
  </label>
</template>
