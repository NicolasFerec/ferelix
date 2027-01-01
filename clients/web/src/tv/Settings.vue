<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { auth } from "../api/client";
import { playbackChanges, playbackLanguages } from "../services/playbackPreferences";
import type { Schema } from "./media";
import { controls, focus, keyName, restore } from "./navigation";

const props = defineProps<{ initial: Schema["PlaybackPreferences"] }>();
const emit = defineEmits<{ close: [] }>();
const { t, locale } = useI18n();
const draft = ref({ ...props.initial });
const languages = computed(() =>
    playbackLanguages(
        locale.value,
        draft.value.preferred_audio_language || "",
        draft.value.preferred_subtitle_language || "",
    ),
);
const busy = ref(false);
const error = ref(false);
function navigate(event: KeyboardEvent) {
    const key = keyName(event);
    const all = controls();
    const current = event.target as HTMLElement;
    const index = all.indexOf(current);
    if (index < 0) return;
    if (key === "ArrowUp" || key === "ArrowDown") {
        event.preventDefault();
        event.stopPropagation();
        const footer = all.length - 2;
        if (key === "ArrowUp") focus(all[Math.min(index, footer) - 1]);
        else if (index < footer) focus(all[index + 1]);
    }
}
async function save() {
    if (busy.value) return;
    busy.value = true;
    try {
        await auth.updatePlaybackPreferences(playbackChanges(props.initial, draft.value));
        emit("close");
    } catch {
        error.value = true;
        busy.value = false;
        void restore();
    }
}
</script>
<template>
    <main class="preferences" @keydown="navigate">
        <h2>{{ t("preferences.title") }}</h2>
        <p>{{ t("defaults") }}</p>
        <section>
            <label
                >{{ t("preferences.audioLanguage") }}
                <select v-model="draft.preferred_audio_language">
                    <option :value="null">{{ t("preferences.defaultTrack") }}</option>
                    <option
                        v-for="lang in languages.filter(
                            (l) => !l.value.includes('-') || l.value === draft.preferred_audio_language,
                        )"
                        :key="lang.value"
                        :value="lang.value"
                    >
                        {{ lang.label }}
                    </option>
                </select></label
            >
            <label
                >{{ t("preferences.subtitleMode") }}
                <select v-model="draft.subtitle_mode">
                    <option v-for="mode in ['off', 'forced', 'always']" :key="mode" :value="mode">
                        {{ t("preferences." + mode) }}
                    </option>
                </select></label
            >
            <template v-if="draft.subtitle_mode !== 'off'">
                <label
                    >{{ t("preferences.subtitleLanguage") }}
                    <select v-model="draft.preferred_subtitle_language">
                        <option :value="null">{{ t("preferences.defaultTrack") }}</option>
                        <option v-for="lang in languages" :key="lang.value" :value="lang.value">
                            {{ lang.label }}
                        </option>
                    </select></label
                >
                <button
                    type="button"
                    role="switch"
                    :aria-checked="draft.prefer_sdh"
                    @click="draft.prefer_sdh = !draft.prefer_sdh"
                >
                    {{ t("preferences.preferSdh") }}<i />
                </button>
            </template>
            <button
                type="button"
                role="switch"
                :aria-checked="draft.autoplay_next_episode"
                @click="draft.autoplay_next_episode = !draft.autoplay_next_episode"
            >
                {{ t("autoplay") }}<i />
            </button>
        </section>
        <footer>
            <span v-if="error" class="error">{{ t("preferences.saveFailed") }}</span>
            <button type="button" :disabled="busy" @click="emit('close')">{{ t("cancel") }}</button>
            <button type="button" class="primary" :disabled="busy" @click="save">{{ t("save") }}</button>
        </footer>
    </main>
</template>
