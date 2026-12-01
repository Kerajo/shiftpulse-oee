<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import App from './App.vue'

function shiftKey() {
  const query = new URLSearchParams(location.search)
  return JSON.stringify([query.get('machine'), query.get('shift')])
}

const activeKey = ref(shiftKey())

function syncShift() {
  if (new URLSearchParams(location.search).get('view') === 'report') return
  activeKey.value = shiftKey()
}

function openShift(url: string) {
  window.history.pushState(null, '', url)
  syncShift()
  window.scrollTo({ top: 0 })
}

onMounted(() => window.addEventListener('popstate', syncShift))
onBeforeUnmount(() => window.removeEventListener('popstate', syncShift))
</script>

<template>
  <App :key="activeKey" @open-shift="openShift" />
</template>
