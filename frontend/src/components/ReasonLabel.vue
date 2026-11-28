<script setup lang="ts">
import { categoryLabels, type Reason } from '../api'
import UiIcon from './UiIcon.vue'

defineProps<{ category: Reason }>()
const icons = { breakdown: 'wrench', changeover: 'sliders', material: 'product', other: 'more', unclassified: 'info' } as const
</script>

<template>
  <span class="reason-label"><UiIcon :name="icons[category]" />{{ categoryLabels[category] }}</span>
</template>

<style scoped>
.reason-label { display: inline-flex; align-items: center; gap: .4em; vertical-align: middle; }
.reason-label .icon { flex: none; width: 1.15em; height: 1.15em; }
</style>
