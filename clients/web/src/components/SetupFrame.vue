<script setup lang="ts">
defineProps<{ step: 0 | 1 | 2 | 3 }>();
const stages = ["account", "libraries", "remote", "summary"];
</script>

<template>
  <main id="main-content" class="auth-layout min-h-dvh px-5 py-8 sm:py-12">
    <div class="mx-auto max-w-3xl space-y-6">
      <header class="flex items-center justify-between gap-4">
        <img src="/assets/brand/ferelix-wordmark.svg" alt="Ferelix" width="156" height="50" class="h-auto w-32 sm:w-39" />
        <slot name="exit" />
      </header>
      <ol class="grid grid-cols-4 gap-2 text-xs sm:gap-3 sm:text-sm">
        <li v-for="(stage, index) in stages" :key="stage" :aria-current="index === step ? 'step' : undefined"
            class="border-t-2 pt-3 text-center sm:text-left" :class="index <= step ? 'border-primary-400 text-primary-300' : 'border-outline text-muted'">
          <span class="sm:mr-1">{{ index < step ? '✓' : index + 1 }}</span>
          <span class="sr-only sm:not-sr-only">{{ $t('onboarding.' + stage) }}</span>
        </li>
      </ol>
      <p class="text-sm text-primary-300 sm:hidden">{{ $t('onboarding.' + stages[step]) }}</p>
      <slot />
    </div>
  </main>
</template>
