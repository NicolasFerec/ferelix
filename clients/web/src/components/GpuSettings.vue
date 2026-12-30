<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { type GpuPolicy, type GpuRule, type HardwareAccelerationStatus } from "@/api/client";

import { codecLabel, gpuCapabilities, gpuName } from "@/services/gpuDisplay";

const { t } = useI18n();
const props = defineProps<{
  devices: HardwareAccelerationStatus["devices"];
  disabled: boolean;
}>();
const policy = defineModel<GpuPolicy>({ required: true });

const groups = computed(() => {
  const hardware = new Map<string, NonNullable<HardwareAccelerationStatus["devices"]>>();
  for (const device of props.devices ?? []) {
    const key = device.physical_id || device.id;
    hardware.set(key, [...(hardware.get(key) ?? []), device]);
  }
  const order = policy.value.order ?? [];
  const rank = (key: string) => (order.includes(key) ? order.indexOf(key) : order.length);
  const names = Array.from(hardware.values(), (devices) => gpuName(devices, t("settings.gpu.generic")));
  return Array.from(hardware, ([key, devices], i) => ({
    key,
    integrated: devices.some((d) => d.integrated),
    name:
      names.indexOf(names[i]) === names.lastIndexOf(names[i])
        ? names[i]
        : names[i] + " · " + names.slice(0, i + 1).filter((n) => n === names[i]).length,
    capabilities: gpuCapabilities(devices),
    offline: devices.every((d) => !d.available),
    rule: policy.value.devices?.[key] ?? { enabled: true, priority: 0, sessions: 0 },
  })).sort(
    (a, b) =>
      rank(a.key) - rank(b.key) ||
      b.rule.priority - a.rule.priority ||
      Number(b.integrated) - Number(a.integrated),
  );
});
const enabled = computed(() => groups.value.filter((g) => g.rule.enabled));
const inactive = computed(() => groups.value.filter((g) => !g.rule.enabled));
const dragging = ref("");
const over = ref("");
function move(key: string, index: number) {
  if (props.disabled) return;
  const keys = enabled.value.map((g) => g.key);
  const from = keys.indexOf(key);
  if (from < 0 || index < 0 || index >= keys.length || from === index) return;
  keys.splice(from, 1);
  keys.splice(index, 0, key);
  // Keep the relative slots of disabled devices when moving active ones.
  const order = groups.value.map((g) => (g.rule.enabled ? (keys.shift() ?? g.key) : g.key));
  const absent = (policy.value.order ?? []).filter((k) => !order.includes(k));
  policy.value = { ...policy.value, order: [...order, ...absent].slice(0, 128) };
}
function resetOrder() {
  const devices = Object.fromEntries(
    Object.entries(policy.value.devices ?? {}).map(([key, rule]) => [key, { ...rule, priority: 0 }]),
  );
  policy.value = { ...policy.value, devices, order: [] };
}
function endDrag() {
  dragging.value = "";
  over.value = "";
}
function drop(index: number) {
  move(dragging.value, index);
  endDrag();
}
function change(key: string, rule: GpuRule, delta: Partial<GpuRule>) {
  policy.value = { ...policy.value, devices: { ...policy.value.devices, [key]: { ...rule, ...delta } } };
}
function numberInput(event: Event) {
  const input = event.target as HTMLInputElement;
  const sessions = Math.min(Number(input.max), Math.max(Number(input.min), Math.round(Number(input.value))));
  input.value = sessions ? String(sessions) : "";
  return sessions;
}
</script>
<template>
  <fieldset class="space-y-4 min-w-0" :disabled="disabled">
    <label v-if="enabled.length > 1" class="block field-label"
      >{{ t("settings.gpu.strategy") }}
      <select
        id="gpu-strategy"
        :value="policy.strategy"
        class="field-input mt-2"
        @change="
          policy = {
            ...policy,
            strategy: ($event.target as HTMLSelectElement).value as GpuPolicy['strategy'],
          }
        "
      >
        <option v-for="mode in ['balanced', 'performance', 'energy']" :key="mode" :value="mode">
          {{ t("settings.gpu." + mode) }}
        </option>
      </select></label
    >

    <div v-if="groups.length" class="space-y-2">
      <div class="flex justify-between items-center gap-2">
        <h4 class="font-semibold">{{ t("settings.gpu.allowed") }} ({{ enabled.length }})</h4>
        <button
          type="button"
          v-if="enabled.length > 1 && (policy.order?.length || groups.some((g) => g.rule.priority))"
          class="text-sm text-primary-400 hover:underline"
          @click="resetOrder"
        >
          {{ t("settings.gpu.reset") }}
        </button>
      </div>
      <p v-if="enabled.length !== 1" class="text-sm text-muted">
        {{ t(enabled.length ? "settings.gpu.help" : "settings.gpu.none") }}
      </p>
    </div>
    <div v-if="enabled.length" class="gpu-grid">
      <article
        v-for="({ key, rule, integrated, name: label, capabilities, offline }, index) in enabled"
        :key="key"
        :data-gpu="key"
        class="rounded-xl border p-4 flex flex-col gap-4 min-w-0 text-sm transition-colors"
        :class="over === key && dragging !== key ? 'border-primary-400 bg-surface-raised' : 'border-outline'"
        @dragover.prevent="over = key"
        @drop.prevent="drop(index)"
      >
        <header class="flex items-center gap-3">
          <fieldset
            v-if="enabled.length > 1"
            :draggable="!disabled"
            :tabindex="disabled ? -1 : 0"
            :aria-label="label + ' · ' + t('settings.gpu.drag')"
            aria-keyshortcuts="ArrowUp ArrowDown ArrowLeft ArrowRight"
            @keydown.left.prevent="move(key, index - 1)"
            @keydown.right.prevent="move(key, index + 1)"
            @keydown.up.prevent="move(key, index - 1)"
            @keydown.down.prevent="move(key, index + 1)"
            :title="t('settings.gpu.drag')"
            class="flex items-center gap-1 cursor-grab text-muted hover:text-white active:cursor-grabbing"
            @dragstart="
              dragging = key;
              $event.dataTransfer?.setData('text/plain', key);
            "
            @dragend="endDrag"
          >
            <svg width="16" height="24" viewBox="0 0 16 24" fill="currentColor" aria-hidden="true">
              <g v-for="y in [5, 12, 19]" :key="y">
                <circle cx="5" :cy="y" r="1.7" />
                <circle cx="11" :cy="y" r="1.7" />
              </g>
            </svg>
            <span class="rounded-md bg-surface-raised text-white font-semibold tabular-nums text-center min-w-6 px-1 py-0.5" data-rank>{{ index + 1 }}</span>
          </fieldset>
          <label class="flex items-center gap-3 min-w-0 flex-1 cursor-pointer">
            <input
              type="checkbox"
              role="switch"
              aria-checked="true"
              class="admin-switch order-last ml-auto shrink-0"
              checked
              @change="change(key, rule, { enabled: false })"
            />
            <span class="flex flex-wrap items-center gap-2 min-w-0 break-words">
              <strong class="text-base">{{ label }}</strong>
              <span v-if="integrated" class="rounded-md bg-primary-500/15 text-primary-200 px-2 py-1 text-xs">{{
                t("settings.gpu.integrated")
              }}</span>
            </span>
          </label>
          <span v-if="offline" class="text-xs text-muted">{{ t(capabilities.decode.length ? "settings.gpu.decodeOnly" : "settings.gpu.offline") }}</span>
        </header>
        <dl class="space-y-2 min-w-0 flex-1">
          <template v-for="(codecs, mode) in capabilities" :key="mode">
            <div v-if="codecs.length" class="grid grid-cols-[6rem_1fr] items-start gap-2">
              <dt class="py-0.5 text-muted">{{ t("settings.gpu." + mode) }}</dt>
              <dd class="flex flex-wrap gap-1.5">
              <span v-for="codec in codecs" :key="codec" class="rounded-md bg-primary-500/15 text-primary-200 px-2 py-1 text-xs font-medium">
                {{ codecLabel(codec) }}
              </span>
              </dd>
            </div>
          </template>
        </dl>
        <div class="flex items-center flex-wrap justify-between gap-2 border-t border-outline pt-3">
          <label :for="'sessions-' + key" class="block text-muted">{{ t("settings.gpu.sessions") }}</label>
          <div class="relative w-36">
            <input
              :id="'sessions-' + key"
              type="number"
              min="0"
              max="128"
              inputmode="numeric"
              class="field-input px-3 py-2 text-sm rounded-lg placeholder:text-gray-200"
              :class="{ 'pr-9': rule.sessions }"
              :placeholder="t('settings.gpu.noLimit')"
              :value="rule.sessions || ''"
              @change="change(key, rule, { sessions: numberInput($event) })"
            />
            <button
              v-if="rule.sessions"
              type="button"
              class="absolute inset-y-0 right-0 w-9 text-muted hover:text-white"
              :aria-label="t('settings.gpu.resetSessions') + ' · ' + label"
              :title="t('settings.gpu.resetSessions')"
              @click="change(key, rule, { sessions: 0 })"
            >
              <svg class="size-4 mx-auto" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
                <path d="M4 4l8 8M12 4l-8 8" />
              </svg>
            </button>
          </div>
        </div>
      </article>
    </div>
    <section v-if="inactive.length" class="space-y-2" data-disabled-gpus>
      <h4 class="font-semibold">{{ t("settings.gpu.disabled") }} ({{ inactive.length }})</h4>
      <div class="gpu-grid">
        <label
          v-for="group in inactive"
          :key="group.key"
          class="flex items-center gap-3 rounded-lg border border-outline p-4 cursor-pointer text-sm text-muted hover:text-white"
        >
          <input
            type="checkbox"
            role="switch"
            aria-checked="false"
            class="admin-switch order-last ml-auto shrink-0"
            @change="change(group.key, group.rule, { enabled: true })"
          />
          <span>{{ group.name }}</span>
        </label>
      </div>
    </section>
  </fieldset>
</template>

<style scoped>
.gpu-grid {
  display: grid;
  gap: 1rem;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, max(24rem, 46%)), 1fr));
}
</style>
