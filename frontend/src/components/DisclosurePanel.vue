<script setup lang="ts">
import { nextTick, ref, useId, watch } from 'vue'
import { arrivalsOnly } from '../motion'
import UiIcon from './UiIcon.vue'

defineProps<{ label: string; buttonClass?: string; bodyClass?: string; bodyTarget?: string }>()
const open = defineModel<boolean>('open', { default: false })
const bodyId = useId()
const button = ref<HTMLButtonElement | null>(null)
const body = ref<HTMLDivElement | null>(null)
const renderContent = ref(open.value)

watch(open, async (expanded, _, onCleanup) => {
  if (expanded) {
    renderContent.value = true
    return
  }
  if (body.value?.contains(document.activeElement)) {
    button.value?.focus({ preventScroll: true })
  }
  // Keep the content's natural height until the grid has finished collapsing.
  // A new toggle cancels this cleanup; it must not unmount the reopened content.
  let cancelled = false
  onCleanup(() => { cancelled = true })
  await nextTick()
  if (cancelled) return
  const transitions = body.value?.getAnimations() ?? []
  await Promise.allSettled(transitions.map(transition => transition.finished))
  if (!cancelled) renderContent.value = false
}, { flush: 'pre' })
</script>

<template>
  <button ref="button" type="button" class="disclosure-toggle" :class="buttonClass"
    :aria-expanded="open" :aria-controls="bodyId" @click="open = !open">
    {{ label }} <UiIcon name="arrow" />
  </button>
  <Teleport :to="bodyTarget || 'body'" :disabled="!bodyTarget" :defer="!!bodyTarget">
  <div :id="bodyId" ref="body" class="disclosure-body" :data-open="open"
    :inert="!open" :aria-hidden="!open">
    <div v-auto-animate="arrivalsOnly" class="disclosure-clip">
      <div v-if="renderContent" class="disclosure-content" :class="bodyClass"><slot /></div>
    </div>
  </div>
  </Teleport>
</template>

<style>
:where(.disclosure-toggle) {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 0; border: 0; background: transparent; color: inherit; font: inherit; text-align: start;
}
:where(.disclosure-toggle:hover) { color: var(--accent); }
.disclosure-toggle > .icon { width: 13px; height: 13px; transform: rotate(90deg); }
.disclosure-toggle[aria-expanded="true"] > .icon { transform: rotate(-90deg); }
.disclosure-body {
  display: grid; grid-template-rows: 0fr; min-width: 0; visibility: hidden;
  /* Keep the browser's scroll anchor out of the shrinking content. */
  overflow-anchor: none;
}
.disclosure-body[data-open="true"] { grid-template-rows: 1fr; visibility: visible; }
.disclosure-clip { min-height: 0; overflow: hidden; }
.disclosure-content { display: flow-root; }
@media (prefers-reduced-motion: no-preference) {
  .disclosure-toggle > .icon { transition: transform var(--motion-fast) var(--motion-ease); }
  .disclosure-body {
    transition: grid-template-rows var(--motion-panel) var(--motion-ease), visibility 0s linear var(--motion-panel);
  }
  .disclosure-body[data-open="true"] { transition-delay: 0s; }
}
</style>
