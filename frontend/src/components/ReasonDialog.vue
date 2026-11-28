<script setup lang="ts">
import { onBeforeUnmount, ref, watchEffect } from 'vue'
import { categories, categoryLabels, type Category } from '../api'
import { range } from '../format'
import { arrivalsOnly } from '../motion'

const props = defineProps<{
  open: boolean
  start: string
  end: string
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
          <p id="reason-dialog-period">Остановка {{ range(start, end) }}</p>
        </header>
        <fieldset :disabled="saving">
          <legend class="sr-only">Причина остановки</legend>
          <label v-for="category in categories" :key="category">
            <input v-model="selected" type="radio" name="stop-reason" :value="category"
              :autofocus="category === (current ?? categories[0])" />
            {{ categoryLabels[category] }}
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
  width: min(25rem, calc(100% - 24px)); max-height: calc(100dvh - 24px);
  margin: auto; padding: 0; border: 1px solid var(--line); border-radius: 18px;
  background: white; color: var(--ink); font: inherit;
}
.reason-dialog::backdrop { background: rgb(34 35 33 / 30%); }
:global(html:has(.reason-dialog[open])) { overflow: hidden; }
.reason-dialog form { display: grid; gap: 18px; padding: 22px; }
.reason-dialog header p { margin-top: 4px; color: var(--muted); }
.reason-dialog fieldset { display: grid; gap: 5px; min-width: 0; margin: 0; padding: 0; border: 0; }
.reason-dialog label {
  display: flex; align-items: center; gap: 10px; min-height: 42px; padding: 8px 12px;
  border: 1px solid var(--line); border-radius: 9px; cursor: pointer;
}
.reason-dialog label:hover { background: var(--canvas); }
.reason-dialog label:has(:checked) { background: var(--accent-tint); border-color: var(--accent); }
.reason-dialog input { width: 16px; height: 16px; margin: 0; accent-color: var(--accent); }
.reason-dialog footer { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
@media (prefers-reduced-motion: no-preference) {
  .reason-dialog, .reason-dialog::backdrop {
    opacity: 0;
    transition: opacity var(--motion-fast) var(--motion-ease),
      display var(--motion-fast) allow-discrete, overlay var(--motion-fast) allow-discrete;
  }
  .reason-dialog[open], .reason-dialog[open]::backdrop { opacity: 1; }
  .reason-dialog:not([open]), .reason-dialog:not([open])::backdrop { pointer-events: none; }
  .reason-dialog label {
    transition: border-color var(--motion-fast) var(--motion-ease), background-color var(--motion-fast) var(--motion-ease);
  }
  @starting-style {
    .reason-dialog[open], .reason-dialog[open]::backdrop { opacity: 0; }
  }
}
</style>
