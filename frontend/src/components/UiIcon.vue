<script setup lang="ts">
defineProps<{ name: 'mark' | 'shift' | 'live' | 'import' | 'arrow' | 'spark' | 'check' | 'info' | 'calendar' | 'clock' | 'note' }>()
</script>

<template>
  <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65"
    stroke-linecap="round" stroke-linejoin="round" class="icon">
    <path v-if="name === 'mark'" d="M3 21V9l6-4v5l6-4v5l6-3v13H3Zm4-5h2m3 0h2m3 0h1" />
    <path v-else-if="name === 'shift'" d="M4 5h16v14H4zM4 10h16m-10 0v9m4-3h3m-3-3h3" />
    <path v-else-if="name === 'live'" d="M2 13h5l3-7 4 13 3-6h5" />
    <path v-else-if="name === 'import'" d="M12 3v12m-4-4 4 4 4-4M4 16v4h16v-4" />
    <path v-else-if="name === 'arrow'" d="m9 6 6 6-6 6" />
    <path v-else-if="name === 'spark'" d="M12 3l1.9 6.1L20 11l-6.1 1.9L12 19l-1.9-6.1L4 11l6.1-1.9L12 3Zm7 13v5m-2.5-2.5h5" />
    <path v-else-if="name === 'check'" d="m5 12 4 4L19 6" />
    <template v-else-if="name === 'calendar'"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18"/></template>
    <template v-else-if="name === 'clock'"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></template>
    <path v-else-if="name === 'note'" d="M5 3h10l4 4v14H5zM14 3v5h5M8 12h8m-8 4h6" />
    <template v-else><circle cx="12" cy="12" r="9" /><path d="M12 11v5m0-8h.01" /></template>
  </svg>
</template>
