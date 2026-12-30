<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { auth, type User } from "@/api/client";

const props = defineProps<{ user: User | null; paired?: boolean }>();
const emit = defineEmits<{saved:[user:User]}>();
const { t, locale } = useI18n();
function defaults(user: User | null) {
  return {
    preferred_audio_language: user?.preferred_audio_language ?? null,
    preferred_subtitle_language: user?.preferred_subtitle_language ?? null,
    subtitle_mode: user?.subtitle_mode ?? "off",
    prefer_sdh: user?.prefer_sdh ?? false,
    autoplay_next_episode: user?.autoplay_next_episode ?? true,
  };
}
let initial = defaults(props.user);
const audioLanguage = ref(initial.preferred_audio_language ?? "");
const subtitleLanguage = ref(initial.preferred_subtitle_language ?? "");
const preferSdh = ref(initial.prefer_sdh);
const subtitleMode = ref(initial.subtitle_mode);
const autoplayNext = ref(initial.autoplay_next_episode);
const pending = ref(false);
const error = ref("");
const saved = ref(false);
const languageCodes = "aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu".split(" ");
const subtitleRegions = ["fr-fr", "fr-ca", "en-us", "en-gb", "es-es", "es-mx", "pt-br", "pt-pt", "zh-cn", "zh-tw"];
const languages = computed(() => {
  if (!props.user) return [];
  const names = new Intl.DisplayNames([locale.value], {type:"language",languageDisplay:"standard"});
  const codes = new Set([...languageCodes, ...subtitleRegions, audioLanguage.value, subtitleLanguage.value].filter(Boolean));
  return [...codes].map(value => {
    let label = value;
    try { label = names.of(value) || value; } catch { /* Preserve unfamiliar stored language codes. */ }
    return {value, label};
  }).sort((a,b) => a.label.localeCompare(b.label, locale.value));
});
const audioLanguages = computed(() => languages.value.filter(({value}) => !value.includes("-") || value === audioLanguage.value));
async function save() {
  if (!props.user || pending.value) return;
  pending.value = true;
  saved.value = false;
  error.value = "";
  try {
    const preferences = {
      preferred_audio_language: audioLanguage.value || null,
      preferred_subtitle_language: subtitleLanguage.value || null,
      subtitle_mode: subtitleMode.value,
      prefer_sdh: preferSdh.value,
      autoplay_next_episode: autoplayNext.value,
    };
    // A preference changed on another device must survive an unrelated edit.
    const changes = Object.fromEntries(
      Object.entries(preferences).filter(([key, value]) => initial[key as keyof typeof preferences] !== value),
    );
    const user = props.paired
      ? { ...props.user, ...await auth.updatePlaybackPreferences(changes) }
      : await auth.updateCurrentUser(changes);
    initial = defaults(user);
    audioLanguage.value = initial.preferred_audio_language ?? "";
    subtitleLanguage.value = initial.preferred_subtitle_language ?? "";
    subtitleMode.value = initial.subtitle_mode;
    preferSdh.value = initial.prefer_sdh;
    autoplayNext.value = initial.autoplay_next_episode;
    emit("saved", user);
    saved.value = true;
  } catch { error.value = t("preferences.saveFailed"); }
  finally { pending.value = false; }
}
</script>

<template>
  <form class="surface-panel space-y-6 p-6 sm:p-8" :aria-busy="pending" :inert="pending" @submit.prevent="save" @change="saved = false">
    <div><h2 class="text-xl font-semibold">{{ $t('preferences.title') }}</h2><p class="mt-2 text-sm leading-6 text-muted">{{ $t('preferences.description') }}</p></div>
    <p v-if="error" role="alert" class="form-error">{{ error }}</p>
    <div class="space-y-2"><label for="preferred-audio" class="field-label">{{ $t('preferences.audioLanguage') }}</label><select id="preferred-audio" v-model="audioLanguage" class="field-input"><option value="">{{ $t('preferences.defaultTrack') }}</option><option v-for="language in audioLanguages" :key="language.value" :value="language.value">{{ language.label }}</option></select></div>
    <div class="space-y-2"><label for="subtitle-mode" class="field-label">{{ $t('preferences.subtitleMode') }}</label><select id="subtitle-mode" v-model="subtitleMode" class="field-input"><option value="off">{{ $t('preferences.off') }}</option><option value="forced">{{ $t('preferences.forced') }}</option><option value="always">{{ $t('preferences.always') }}</option></select><p class="text-xs leading-relaxed text-muted">{{ $t('preferences.forcedHelp') }}</p></div>
    <div v-if="subtitleMode !== 'off'" class="space-y-2"><label for="preferred-subtitle" class="field-label">{{ $t('preferences.subtitleLanguage') }}</label><select id="preferred-subtitle" v-model="subtitleLanguage" class="field-input"><option value="">{{ $t('preferences.defaultTrack') }}</option><option v-for="language in languages" :key="language.value" :value="language.value">{{ language.label }}</option></select></div>
    <label v-if="subtitleMode !== 'off'" class="flex items-start gap-3 text-sm leading-6">
      <input id="prefer-sdh" v-model="preferSdh" type="checkbox" class="mt-1 size-4 accent-primary-500" />
      <span>{{ $t('preferences.preferSdh') }}</span>
    </label>
    <label class="flex items-start gap-3 text-sm leading-6"><input v-model="autoplayNext" type="checkbox" class="mt-1 size-4 accent-primary-500" /><span>{{ $t('items.autoplayPreference') }}</span></label>
    <p class="text-xs leading-relaxed text-muted">{{ $t('preferences.fallback') }}</p>
    <p v-if="saved" role="status" class="text-sm text-emerald-300">{{ $t('preferences.saved') }}</p>
    <button type="submit" :disabled="pending" class="button-secondary w-full">{{ pending ? $t('common.loading') : $t('common.save') }}</button>
  </form>
</template>
