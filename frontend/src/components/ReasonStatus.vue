<script setup lang="ts">
import type { StopSummary } from './StopDetailPanel.vue'
import UiIcon from './UiIcon.vue'

defineProps<{ state: StopSummary['state']; label: string }>()
const icons = { pending: 'info', proposed: 'spark', confirmed: 'check', clarify: 'info', error: 'info' } as const
</script>

<template>
  <span class="reason-status" :class="state"><UiIcon :name="icons[state]" />{{ label }}</span>
</template>
