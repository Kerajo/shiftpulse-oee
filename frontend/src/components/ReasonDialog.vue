<script setup lang="ts">
import { onBeforeUnmount, ref, watchEffect } from 'vue'
import { categories, type Category, type StopDetail } from '../api'
import { minutes, range } from '../format'
import { arrivalsOnly } from '../motion'
import ReasonLabel from './ReasonLabel.vue'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  open: boolean
  stop: StopDetail
  current: Category | null
  saving: boolean
  error?: string | null
}>()
const emit = defineEmits<{ close: []; save: [category: Category] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const selected = ref(props.current)

// Keep the element mounted so the browser can animate leaving the top layer.
watchEffect(() => {
  const element = dialog.value
  if (!element) return
  if (props.open && !element.open) {
    selected.value = props.current
    element.showModal()
  } else if (!props.open && element.open) {
    element.close()
  }
}, { flush: 'post' })
onBeforeUnmount(() => dialog.value?.close())

function dismiss() {
  if (props.open && !props.saving) emit('close')
}
function submit() {
  if (props.open && selected.value && !props.saving) emit('save', selected.value)
}
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" :inert="!open" class="reason-dialog" aria-labelledby="reason-dialog-title"
      aria-describedby="reason-dialog-period" @cancel.prevent="dismiss" @click.self="dismiss">
      <form v-auto-animate="arrivalsOnly" :aria-busy="saving" @submit.prevent="submit">
        <header>
          <h2 id="reason-dialog-title">{{ current ? 'Изменить причину' : 'Выбрать причину' }}</h2>
          <p id="reason-dialog-period" class="stop-context">
            <span class="stop-id">Остановка {{ stop.record_id }}</span>
            <span><UiIcon name="clock" />{{ range(stop.start, stop.end) }} · {{ minutes(stop.duration_seconds) }} мин</span>
          </p>
        </header>
        <fieldset :disabled="saving">
          <legend class="sr-only">Причина остановки</legend>
          <label v-for="category in categories" :key="category">
            <ReasonLabel :category="category" />
            <input v-model="selected" type="radio" name="stop-reason" :value="category"
              :autofocus="category === (current ?? categories[0])" />
          </label>
        </fieldset>
        <p v-if="error" class="text-error" role="alert">{{ error }}</p>
        <footer>
          <button type="button" class="button secondary" :disabled="saving" @click="dismiss">Отмена</button>
          <button type="submit" class="button primary" :disabled="!selected || saving">
            {{ saving ? 'Сохранение…' : 'Сохранить' }}
          </button>
        </footer>
      </form>
    </dialog>
  </Teleport>
</template>

<style scoped>
.reason-dialog {
  width: min(28rem, calc(100% - 24px)); max-height: calc(100dvh - 24px);
  margin: auto; padding: 0; border: 1px solid var(--line); border-radius: 18px;
  background: white; color: var(--ink); font: inherit; box-shadow: 0 16px 60px rgb(27 26 22 / 15%);
}
.reason-dialog::backdrop { background: rgb(34 35 33 / 30%); }
:global(html:has(.reason-dialog[open])) { overflow: hidden; }
.reason-dialog form { --inset: clamp(16px, 4vw, 24px); display: grid; gap: 18px; padding: var(--inset) var(--inset) 0; }
.reason-dialog h2 { font-size: 1.375rem; }
.stop-context { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; margin-top: 9px; color: var(--muted); font-size: var(--text-label); }
.stop-context span { display: inline-flex; align-items: center; gap: 5px; }
.stop-context .icon { width: 14px; height: 14px; }
.stop-id { padding: 3px 7px; border-radius: 5px; background: var(--canvas); color: var(--ink); font-weight: 550; }
.reason-dialog fieldset { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 8px; min-width: 0; margin: 0; padding: 0; border: 0; }
.reason-dialog label {
  position: relative; display: flex; align-items: end; min-height: 82px; padding: 12px 14px;
  border: 1px solid var(--line); border-radius: 11px; cursor: pointer;
}
.reason-dialog label:has(input:enabled:not(:checked)):hover { background: var(--canvas); }
.reason-dialog label :deep(.reason-label) { flex-direction: column; align-items: start; gap: 9px; font-weight: 560; }
.reason-dialog label :deep(.icon) { width: 19px; height: 19px; color: var(--muted); }
.reason-dialog label:has(:checked) { background: var(--accent-tint); border-color: var(--accent); }
.reason-dialog label:has(:checked) :deep(.reason-label .icon) { color: var(--accent); }
.reason-dialog input { position: absolute; inset-block-start: 13px; inset-inline-end: 13px; width: 16px; height: 16px; margin: 0; accent-color: var(--accent); }
.reason-dialog label:has(:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; }
.reason-dialog input:focus-visible { outline: none; }
.reason-dialog footer { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; border-top: 1px solid var(--line); padding: 13px var(--inset); margin-inline: calc(-1 * var(--inset)); }
@media (max-width: 380px) {
  .reason-dialog fieldset { grid-template-columns: 1fr; }
  .reason-dialog label { min-height: 44px; align-items: center; padding: 9px 38px 9px 12px; }
  .reason-dialog label :deep(.reason-label) { flex-direction: row; align-items: center; }
}
@media (prefers-reduced-motion: no-preference) {
  .reason-dialog, .reason-dialog::backdrop {
    opacity: 0;
    transition-property: opacity, display, overlay;
    transition-duration: var(--motion-fast);
    transition-timing-function: var(--motion-ease);
    transition-behavior: allow-discrete;
  }
  .reason-dialog {
    transform: translateY(8px) scale(.975);
    transition-property: opacity, transform, display, overlay;
  }
  .reason-dialog[open] { transform: none; }
  .reason-dialog[open], .reason-dialog[open]::backdrop {
    opacity: 1;
    transition-duration: var(--motion-panel);
  }
  .reason-dialog:not([open]), .reason-dialog:not([open])::backdrop { pointer-events: none; }
  .reason-dialog label {
    transition: border-color var(--motion-fast) var(--motion-ease), background-color var(--motion-fast) var(--motion-ease);
  }
  @starting-style {
    .reason-dialog[open], .reason-dialog[open]::backdrop { opacity: 0; }
    .reason-dialog[open] { transform: translateY(8px) scale(.975); }
  }
}
</style>
