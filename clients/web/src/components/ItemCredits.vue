<script setup lang="ts">
import { computed, ref } from "vue";
import { items, type ItemDetail } from "@/api/client";
import HorizontalRow from "./HorizontalRow.vue";

const props = defineProps<{ credits: ItemDetail["credits"]; remote?: boolean }>();
const failed = ref(new Set<string>());
type Person = { url?: string; key: string; name: string; roles: Set<string>; portrait: string | null };

function text(value: unknown) {
  return typeof value === "string" ? value.trim() : "";
}

const actors = computed(() => {
  const cast = new Map<string, Person>();
  for (const credit of props.credits) {
    const name = text(credit.name);
    if (!name) continue;
    const department = text(credit.department);
    const acting = credit.group ? credit.group === "cast" : department === "Acting" ||
      (!department && credit.source !== "anidb" && !credit.job);
    if (!acting) continue;
    const key = credit.id ? `${credit.source}:${credit.id}` : name;
    const role = text(credit.role) || text(credit.character) || text(credit.job);
    const person: Person = cast.get(key) ?? { key, name, roles: new Set<string>(), portrait: null };
    if (credit.source === "tmdb" && /^[1-9]\d*$/.test(String(credit.id))) person.url = `/people/${credit.id}`;
    if (role) person.roles.add(role);
    const path = text(credit.portrait_url);
    if (!person.portrait && path.startsWith("/api/v1/items/")) person.portrait = items.artworkUrl(path);
    const portrait = text(credit.portrait);
    if (props.remote && /^https:\/\/image\.tmdb\.org\/t\/p\/w185\/[\w.-]+$/.test(portrait)) person.portrait = portrait;
    cast.set(key, person);
  }
  return [...cast.values()];
});
</script>

<template>
  <div v-if="actors.length" class="page-shell pt-0">
    <HorizontalRow :display-name="$t('metadata.cast')" :count="actors.length">
      <component :is="actor.url ? 'RouterLink' : 'div'" :to="actor.url" :class="{ 'group hover:text-primary-300': actor.url }" v-for="actor in actors" :key="actor.key" class="cast-member w-28 shrink-0 snap-start text-center sm:w-32">
        <div class="relative mx-auto mb-3 grid aspect-2/3 w-24 max-w-full place-items-center overflow-hidden rounded-sm bg-white/5 sm:w-28">
          <img v-if="actor.portrait && !failed.has(actor.portrait)" :src="actor.portrait" alt=""
            referrerpolicy="no-referrer" loading="lazy" decoding="async" width="112" height="168" class="absolute inset-0 size-full object-contain"
            @error="failed.add(actor.portrait)" />
          <svg v-else aria-hidden="true" class="size-3/5 text-white/25" viewBox="0 0 24 24" fill="currentColor">
            <circle cx="12" cy="8" r="5" /><path d="M2 22a10 8 0 0 1 20 0Z" />
          </svg>
        </div>
        <h3 class="group-hover:underline text-sm font-semibold text-balance wrap-anywhere">{{ actor.name }}</h3>
        <p v-if="actor.roles.size" class="mt-1 text-sm text-balance wrap-anywhere text-muted">{{ [...actor.roles].join(" · ") }}</p>
      </component>
    </HorizontalRow>
  </div>
</template>
