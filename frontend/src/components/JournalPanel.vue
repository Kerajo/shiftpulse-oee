<script setup lang="ts">
import { number } from '../format'

defineProps<{
  headingId: string
  title: string
  count: number
  countLabel: string
}>()
</script>

<template>
  <section class="surface journal-panel" :aria-labelledby="headingId">
    <header class="section-heading journal-header">
      <div class="journal-title">
        <h2 :id="headingId" tabindex="-1">{{ title }}</h2>
        <span class="count"><span class="sr-only">{{ countLabel }}: </span>{{ number(count) }}</span>
      </div>
      <slot name="controls" />
    </header>
    <slot />
  </section>
</template>

<style>
.journal-panel { padding: var(--panel-pad-y) var(--panel-pad-x); }
.journal-header { flex-wrap: wrap; gap: 8px 16px; margin-bottom: var(--detail-gap, 10px); }
.journal-title { display: flex; align-items: center; gap: 8px; }
.journal-title .count {
  min-width: 21px; padding: 1px 5px; border-radius: 6px;
  color: light-dark(#615d59, #b9c2c2); background: light-dark(#f2f1ef, #303638); text-align: center; font-size: var(--text-label); font-weight: 600;
}
.journal-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: var(--text-body); }
.journal-table :where(th, td) { padding: var(--entry-pad, 4px) 6px; text-align: start; }
.journal-table th { color: var(--muted); font-size: var(--text-label); font-weight: 500; }
</style>
