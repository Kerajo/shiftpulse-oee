<script setup lang="ts">
defineProps<{ name: 'mark' | 'shift' | 'live' | 'import' | 'arrow' | 'spark' | 'check' | 'info' | 'calendar' | 'clock' | 'note' | 'timeline' | 'journal' | 'product' }>()
</script>

<template>
  <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65"
    stroke-linecap="round" stroke-linejoin="round" class="icon">
    <path v-if="name === 'mark'" d="M3 21V9l6-4v5l6-4v5l6-3v13H3Zm4-5h2m3 0h2m3 0h1" />
    <g v-else-if="name === 'shift'"><rect x="3.5" y="3.5" width="6.8" height="7" rx="1.4"/><rect x="13.7" y="3.5" width="6.8" height="4.3" rx="1.3"/><rect x="3.5" y="14" width="6.8" height="6.5" rx="1.4"/><rect x="13.7" y="11.2" width="6.8" height="9.3" rx="1.4"/></g>
    <path v-else-if="name === 'timeline'" d="M3 7h10m3 0h5M3 12h4m3 0h11M3 17h13m3 0h2" />
    <g v-else-if="name === 'journal'"><rect x="4" y="3" width="16" height="18" rx="2.4"/><path d="M8 8h8m-8 4h8m-8 4h4"/></g>
    <path v-else-if="name === 'product'" d="m12 2.8 8.5 4.5v9.4L12 21.2l-8.5-4.5V7.3L12 2.8Zm0 9.2 8.5-4.7M12 12 3.5 7.3M12 12v9.2" />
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
