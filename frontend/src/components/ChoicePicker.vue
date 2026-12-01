<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import UiIcon from './UiIcon.vue'

type Choice = { value: string; label: string; detail?: string; subtitle?: string }
const props = defineProps<{
  choices: Choice[]; value: string; display: string; label: string; groupLabel: string
  prefix?: string; hint?: string; disabled?: boolean
  buttonTrigger?: boolean
}>()
const emit = defineEmits<{ select: [value: string]; open: [] }>()
const root = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()
const panel = ref<HTMLElement>()
const open = ref(false)
const offset = ref(0)
const id = useId()
let pendingChoice: string | undefined
function position() {
  if (!open.value || !trigger.value || !panel.value) return
  const left = trigger.value.getBoundingClientRect().left
  offset.value = Math.min(0, document.documentElement.getBoundingClientRect().right - left - panel.value.offsetWidth - 8)
}
function close(restore = false) {
  open.value = false
  if (restore) trigger.value?.focus({ preventScroll: true })
}
async function expand() {
  if (open.value || props.disabled) return
  pendingChoice = undefined
  emit('open')
  open.value = true
  await nextTick()
  position()
  const target = panel.value?.querySelector<HTMLButtonElement>('[aria-current="true"]') ?? panel.value?.querySelector('button')
  target?.focus({ preventScroll: true })
  if (target && panel.value) panel.value.scrollTop = Math.max(0, target.offsetTop - panel.value.clientHeight + target.offsetHeight + 5)
}
function choose(choice: Choice) {
  pendingChoice = choice.value
  close(true)
}
function finishClose() {
  // Changing shifts navigates away. Let the menu finish its exit first.
  const choice = pendingChoice
  pendingChoice = undefined
  if (!open.value && !props.disabled && choice !== undefined) emit('select', choice)
}
function step(event: KeyboardEvent) {
  if (!['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return
  const rows = Array.from(panel.value?.querySelectorAll('button') ?? [])
  if (!rows.length) return
  event.preventDefault()
  const index = rows.indexOf(event.target as HTMLButtonElement)
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? rows.length - 1
    : (index + rows.length + (event.key === 'ArrowDown' ? 1 : -1)) % rows.length
  rows[next].focus()
}
function outside(event: Event) {
  if (open.value && !root.value?.contains(event.target as Node)) close()
}
watch(() => props.disabled, disabled => { if (disabled) close() })
onMounted(() => {
  document.addEventListener('pointerdown', outside)
  document.addEventListener('focusin', outside)
  window.addEventListener('resize', position)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', outside)
  document.removeEventListener('focusin', outside)
  window.removeEventListener('resize', position)
})
</script>

<template>
  <div ref="root" class="shift-picker" @keydown.esc.stop.prevent="close(true)">
    <button ref="trigger" type="button" :class="buttonTrigger ? 'button secondary' : 'shift-trigger'" :disabled="disabled"
      :aria-label="label" :aria-expanded="open" :aria-controls="id"
      @click="open ? close() : expand()" @keydown.down.prevent="expand">
      <template v-if="buttonTrigger"><slot name="icon" />{{ display }}</template>
      <template v-else>
        <span v-if="prefix" class="shift-prefix">{{ prefix }}</span>
        <strong>{{ display }}</strong>
        <UiIcon name="arrow" />
      </template>
    </button>
    <Transition name="shift-menu" @after-leave="finishClose">
      <div v-show="open" :id="id" ref="panel" class="picker-panel" :style="{ left: offset + 'px' }"
        role="group" :aria-label="groupLabel" :inert="!open" @keydown="step">
        <p v-if="hint" role="status">{{ hint }}</p>
        <button v-for="choice in choices" :key="choice.value" type="button"
          :aria-current="choice.value === value" @click="choose(choice)">
          <strong>{{ choice.label }}</strong>
          <span v-if="choice.subtitle" class="choice-subtitle">{{ choice.subtitle }}</span>
          <span v-if="choice.detail" class="machine-code">{{ choice.detail }}</span>
          <UiIcon v-if="choice.value === value" name="check" />
        </button>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.shift-picker { position: relative; inline-size: 200px; min-inline-size: max-content; }
.shift-trigger, .picker-panel button { color: var(--ink); font: inherit; }
.shift-trigger { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 38px; padding: 6px 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); font-size: var(--text-body); }
.shift-trigger strong { margin-inline-end: auto; font-weight: 600; }
.shift-prefix { color: var(--muted); }
.shift-trigger:not(:disabled):hover, .shift-trigger[aria-expanded=true] { border-color: var(--accent); }
.shift-trigger .icon { width: 15px; height: 15px; color: var(--muted); transform: rotate(90deg); }
.shift-trigger[aria-expanded=true] .icon { color: var(--accent); transform: rotate(-90deg); }
.shift-trigger:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.picker-panel {
  position: absolute; z-index: 5; top: calc(100% + 6px); width: min(200px, calc(100vw - 16px));
  max-height: min(25rem, 56dvh); overflow-y: auto; overscroll-behavior: contain; padding: 5px;
  background: var(--surface); border: 1px solid var(--line); border-radius: 11px; box-shadow: 0 4px 14px rgb(34 35 33 / 10%);
  transform-origin: top center;
}
.picker-panel p { padding: 6px; color: var(--muted); font-size: var(--text-label); }
.picker-panel button { display: grid; grid-template-columns: max-content 1fr 14px; align-items: center; gap: 8px; width: 100%; padding: 8px 10px; border: 0; border-radius: 6px; background: transparent; text-align: start; line-height: 1.3; }
.picker-panel strong { font-weight: 550; }
.picker-panel button:has(.choice-subtitle) { grid-template-columns: minmax(0, 1fr) 14px; row-gap: 3px; }
.choice-subtitle { grid-column: 1; grid-row: 2; color: var(--muted); font-size: var(--text-label); }
.picker-panel button:has(.choice-subtitle) .icon { grid-column: 2; grid-row: 1 / 3; }
.machine-code { font-size: var(--text-label); color: var(--muted); }
.picker-panel .icon { grid-column: 3; width: 14px; height: 14px; }
.picker-panel button:is(:hover, :focus-visible, [aria-current=true]) { background: var(--accent-tint); }
.picker-panel button[aria-current=true] { color: var(--accent); }
.picker-panel button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }

@media (max-width: 340px) {
  .shift-trigger { gap: 3px; padding-inline: 4px; }
  .shift-trigger .icon { width: 12px; height: 12px; }
}
@media (prefers-reduced-motion: no-preference) {
  .shift-trigger .icon { transition: transform var(--motion-fast) var(--motion-ease); }
  .shift-menu-enter-active, .shift-menu-leave-active { transition: opacity var(--motion-fast) var(--motion-ease), transform var(--motion-fast) var(--motion-ease); }
  .shift-menu-enter-from, .shift-menu-leave-to { opacity: 0; transform: translateY(-4px) scale(.98); }
}
</style>
