<script setup lang="ts">
import { onMounted, ref } from "vue";
import { metadata, type ManagerName, type ManagerConfig } from "@/api/client";

const names = { sonarr: "Sonarr", radarr: "Radarr" } as const;
const empty = (): ManagerConfig => ({ url: "", api_key: "", local_root: "", remote_root: "" });
const forms = ref({ sonarr: empty(), radarr: empty() });
const current = ref<Partial<Record<ManagerName, string>>>({});
const pending = ref(true);
const message = ref("");
onMounted(async () => {
    try {
        const configs = await metadata.managers();
        for (const name of Object.keys(names) as ManagerName[]) {
            const config = configs[name];
            if (config) {
                forms.value[name] = { ...config, api_key: "" };
                current.value[name] = config.url;
            }
        }
    } catch {
        message.value = "failed";
    } finally {
        pending.value = false;
    }
});
async function save(name: ManagerName, remove = false) {
    pending.value = true;
    message.value = "";
    try {
        if (remove) {
            await metadata.removeManager(name);
            forms.value[name] = empty();
            delete current.value[name];
        } else {
            const result = await metadata.configure(name, { ...forms.value[name] });
            forms.value[name] = { ...result, api_key: "" };
            current.value[name] = result.url;
        }
        message.value = "saved";
    } catch {
        message.value = "failed";
    } finally {
        pending.value = false;
    }
}
</script>
<template>
    <section class="surface-panel space-y-4 p-5 sm:p-6">
        <h3 class="text-xl font-semibold text-white">{{ $t("matching.managers") }}</h3>
        <p class="text-sm text-muted">{{ $t("matching.help") }}</p>
        <form v-for="(label, name) in names" :key="name" @submit.prevent="save(name)">
            <fieldset :disabled="pending" class="grid gap-3 border-t border-outline pt-3 sm:grid-cols-2">
                <h4 class="font-semibold sm:col-span-2">{{ label }}</h4>
                <label class="field-label"
                    >{{ $t("matching.url")
                    }}<input v-model.trim="forms[name].url" type="url" required class="field-input"
                /></label>
                <label class="field-label"
                    >{{ $t("matching.key")
                    }}<input
                        v-model="forms[name].api_key"
                        type="password"
                        autocomplete="new-password"
                        :required="current[name] !== forms[name].url"
                        :placeholder="current[name] ? $t('matching.keep') : ''"
                        class="field-input"
                /></label>
                <label class="field-label"
                    >{{ $t("matching.local")
                    }}<input v-model.trim="forms[name].local_root" required class="field-input"
                /></label>
                <label class="field-label"
                    >{{ $t("matching.remote", { name: label })
                    }}<input v-model.trim="forms[name].remote_root" required class="field-input"
                /></label>
                <div class="flex gap-2 sm:col-span-2">
                    <button class="button-secondary" type="submit">{{ $t("common.save") }}</button>
                    <button v-if="current[name]" type="button" class="button-secondary" @click="save(name, true)">
                        {{ $t("matching.remove") }}
                    </button>
                </div>
            </fieldset>
        </form>
        <p v-if="message" role="status" :class="message === 'failed' ? 'form-error' : 'text-sm text-muted'">
            {{ $t("matching." + message) }}
        </p>
    </section>
</template>
