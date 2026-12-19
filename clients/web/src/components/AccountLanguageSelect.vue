<script setup lang="ts">
import DropdownSelect from "./DropdownSelect.vue";

defineProps<{ id: string }>();
const language = defineModel<string>({ required: true });
const languages = [
  { value: "en", label: "English", flag: "GB" },
  { value: "fr", label: "Français", flag: "FR" },
];
</script>

<template>
  <DropdownSelect :id="id" v-model="language" field :options="languages" />
</template>
