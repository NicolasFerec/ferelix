<script setup lang="ts">
import { computed, ref } from "vue";
import { items, type ItemDetail } from "@/api/client";
import HorizontalRow from "./HorizontalRow.vue";

const props = defineProps<{ credits: ItemDetail["credits"] }>();
const failed = ref(new Set<string>());
type Person = { key: string; name: string; roles: Set<string>; portrait: string | null };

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
    if (role) person.roles.add(role);
    const path = text(credit.portrait_url);
    if (!person.portrait && path.startsWith("/api/v1/items/")) person.portrait = items.artworkUrl(path);
    cast.set(key, person);
  }
  return [...cast.values()];
});
</script>

<template>
  <div v-if="actors.length" class="page-shell pt-0">
    <HorizontalRow :display-name="$t('metadata.cast')" :count="actors.length">
      <div v-for="actor in actors" :key="actor.key" class="cast-member shrink-0 snap-start text-center">
        <div class="relative mx-auto mb-3 grid aspect-square w-24 max-w-full place-items-center overflow-hidden rounded-full bg-white/5 ring-1 ring-white/10 sm:w-32">
          <img v-if="actor.portrait && !failed.has(actor.portrait)" :src="actor.portrait" alt=""
            loading="lazy" decoding="async" width="128" height="128" class="absolute inset-0 size-full object-cover object-center"
            @error="failed.add(actor.portrait)" />
          <svg v-else aria-hidden="true" class="size-3/5 text-white/25" viewBox="0 0 24 24" fill="currentColor">
            <circle cx="12" cy="8" r="5" /><path d="M2 22a10 8 0 0 1 20 0Z" />
          </svg>
        </div>
        <h3 class="text-sm font-semibold text-balance wrap-anywhere">{{ actor.name }}</h3>
        <p v-if="actor.roles.size" class="mt-1 text-sm text-balance wrap-anywhere text-muted">{{ [...actor.roles].join(" · ") }}</p>
      </div>
    </HorizontalRow>
  </div>
</template>

<style scoped>
.cast-member {
  --columns: 3;
  width: calc((100% + 1rem) / var(--columns) - 1rem);
}
@media (min-width: 32rem) { .cast-member { --columns: 4; } }
@media (min-width: 48rem) { .cast-member { --columns: 5; } }
@media (min-width: 60rem) { .cast-member { --columns: 6; } }
@media (min-width: 72rem) { .cast-member { --columns: 7; } }
@media (min-width: 82rem) { .cast-member { --columns: 8; } }
@media (min-width: 92rem) { .cast-member { --columns: 9; } }
</style>
