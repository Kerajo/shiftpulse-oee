<script setup lang="ts">
import LoadingRows from './LoadingRows.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Bell, CheckCheck, ChevronRight, CircleAlert, CircleCheck, CloudOff, ListChecks, X } from '@lucide/vue'
import { api, categoryLabels, overviewUrl, type Notice } from '../api'

const props = defineProps<{ revision: number }>()
const emit = defineEmits<{ follow: [notice: Notice, event: MouseEvent] }>()
const dialog = ref<HTMLDialogElement>()
const items = ref<Notice[]>([])
const loaded = ref(false)
const failed = ref(false)
const read = ref(new Set<string>())
const storageKey = 'shiftpulse.notifications.read.v1'
const titles = {
  confirm: 'Подтвердите причину остановки',
  clarify: 'Уточните причину остановки',
  unavailable: 'Не удалось разобрать остановку',
  finished: 'Демонстрация завершена',
}
const icons = { confirm: ListChecks, clarify: CircleAlert, unavailable: CloudOff, finished: CircleCheck }
// Сервер возвращает актуальные уведомления, а отметки о прочтении хранит браузер.
// Если у остановки изменится предложенная причина, уведомление снова станет непрочитанным.
const key = (n: Notice) => JSON.stringify([n.machine_id, n.shift_id, n.stop_id, n.kind, n.category, n.run_id])
const unread = computed(() => items.value.filter(n => !read.value.has(key(n))).length)
function href(n: Notice) {
  if (n.stop_id) return overviewUrl(n, n.stop_id) + '#stop-heading'
  return '/?' + new URLSearchParams({ view: 'live', machine: n.machine_id, shift: n.shift_id })
}
function loadRead() {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(storageKey) ?? '[]')
    read.value = new Set(Array.isArray(stored) ? stored.filter(value => typeof value === 'string') : [])
  } catch { /* Storage can be unavailable in a private session. */ }
}
function persistRead() {
  try { localStorage.setItem(storageKey, JSON.stringify([...read.value])) } catch { /* Keep read state in memory. */ }
}
function markRead(notices: Notice[]) {
  for (const notice of notices) read.value.add(key(notice))
  persistRead()
}
function follow(n: Notice, event: MouseEvent) {
  markRead([n])
  dialog.value?.close()
  if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) emit('follow', n, event)
}
let timer: ReturnType<typeof setInterval>
let request = 0
async function refresh() {
  if (document.hidden) return
  const seq = ++request
  try {
    const data = await api.notifications()
    if (seq !== request) return
    items.value = data
    loaded.value = true
    failed.value = false
    const active = new Set(data.map(key))
    if ([...read.value].some(id => !active.has(id))) {
      read.value = new Set([...read.value].filter(id => active.has(id)))
      persistRead()
    }
  } catch { if (seq === request) failed.value = true }
}
function open() {
  dialog.value?.showModal()
  void refresh()
}
watch(() => props.revision, refresh)
onMounted(() => {
  loadRead()
  void refresh()
  timer = setInterval(refresh, 20000)
  document.addEventListener('visibilitychange', refresh)
  window.addEventListener('storage', loadRead)
})
onBeforeUnmount(() => {
  ++request
  clearInterval(timer)
  document.removeEventListener('visibilitychange', refresh)
  window.removeEventListener('storage', loadRead)
})
</script>

<template>
  <button type="button" class="notice-trigger" aria-haspopup="dialog"
    :aria-label="'Уведомления' + (unread ? ', непрочитанных ' + unread : '')" @click="open">
    <Bell class="icon" aria-hidden="true" /><span>Уведомления</span><b v-if="unread">{{ unread }}</b>
  </button>
  <Teleport to="body">
    <dialog ref="dialog" class="notice-panel dialog-motion" aria-labelledby="notices-title" @click.self="dialog?.close()">
      <div class="notice-content">
        <header><h2 id="notices-title">Уведомления</h2>
          <button type="button" class="notice-close" aria-label="Закрыть уведомления" autofocus @click="dialog?.close()"><X /></button>
        </header>
        <div v-if="failed" role="alert" class="notice-message">Не удалось обновить уведомления.
          <button class="text-button" @click="refresh">Повторить</button>
        </div>
        <LoadingRows v-else-if="!loaded" class="notice-message" label="Загружаем уведомления" :rows="3" />
        <p v-else-if="!items.length" class="notice-message">Новых уведомлений пока нет.</p>
        <template v-if="items.length">
          <button v-if="unread" type="button" class="notice-read" @click="markRead(items)">
            <CheckCheck class="icon" aria-hidden="true" />Отметить все прочитанными
          </button>
          <ul><li v-for="n in items" :key="key(n)">
            <a :href="href(n)" @click="follow(n, $event)">
              <span class="notice-icon" :class="n.kind"><component :is="icons[n.kind]" class="icon" aria-hidden="true" /></span>
              <span class="notice-copy"><small>{{ n.stop_id || n.shift_id }} · {{ n.machine_id }}</small>
                <strong>{{ titles[n.kind] }}<i v-if="!read.has(key(n))"><span class="sr-only">Непрочитано</span></i></strong>
                <span v-if="n.kind === 'confirm' && n.category">Версия ИИ — {{ categoryLabels[n.category].toLowerCase() }}</span>
                <span v-else-if="n.kind === 'clarify'">Сверьте сообщение станка и заметку мастера.</span>
                <span v-else-if="n.kind === 'unavailable'">Повторите анализ или выберите причину вручную.</span>
                <span v-else>Открыть итоги прогона</span>
              </span><ChevronRight class="icon notice-arrow" aria-hidden="true" />
            </a>
          </li></ul>
        </template>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.notice-trigger { display:flex; align-items:center; gap:12px; padding:8px 16px; min-height:42px; border:0; border-radius:7px; background:transparent; color:var(--muted); font:inherit; font-weight:500; }
.notice-trigger:hover,.notice-close:hover,.notice-read:hover { background:var(--canvas); color:var(--ink); }
.notice-trigger b { margin-inline-start:auto; min-width:20px; padding:2px 5px; border-radius:6px; background:var(--accent-tint); color:var(--accent); font-size:12px; }
.notice-panel { margin:auto; width:min(440px, calc(100% - 24px)); max-height:min(660px, 85dvh); overflow:clip; border:1px solid var(--line); border-radius:18px; padding:0; color:var(--ink); background:var(--surface); box-shadow:0 14px 50px #211e191c; }
.notice-panel[open] { display:flex; flex-direction:column; }
:global(html:has(.notice-panel[open])) { overflow:hidden; }
.notice-panel::backdrop { background:rgb(34 35 33 / 27%); }
.notice-content { display:flex; flex-direction:column; min-height:0; }
.notice-content > :not(ul) { flex:none; }
.notice-panel header { display:flex; align-items:center; justify-content:space-between; padding:15px 18px; border-bottom:1px solid var(--line); }
.notice-close,.notice-read { display:inline-flex; align-items:center; justify-content:center; border:0; color:var(--muted); background:transparent; border-radius:8px; font:inherit; }
.notice-close { width:36px; height:36px; }.notice-close svg { width:18px; }
.notice-read { align-self:flex-start; gap:7px; font-size:13px; margin:6px 10px; padding:8px; }
.notice-panel ul { position:relative; min-height:0; margin:0 6px 8px; padding:4px 2px; list-style:none; overflow-y:auto; overscroll-behavior:contain; }
.notice-panel li + li { border-top:1px solid var(--line); }
.notice-panel li a { display:flex; align-items:center; gap:12px; padding:13px 10px; border-radius:9px; color:inherit; text-decoration:none; }
.notice-panel li a:hover { background:var(--canvas); }
.notice-panel li a:focus-visible { outline-offset:-2px; }
.notice-icon { align-self:flex-start; display:grid; place-items:center; flex:none; width:34px; height:34px; border-radius:10px; }
.confirm { color:light-dark(#265785, #a7cefa); background:light-dark(#eaf2fa, #263d50); }.clarify,.unavailable { color:light-dark(#855016, #edc58a); background:light-dark(#fcf1df, #443923); }.finished { color:light-dark(#34684e, #9ed8bb); background:light-dark(#edf5ef, #243c32); }
.notice-copy { display:grid; gap:3px; font-size:14px; }.notice-copy small,.notice-copy > span { color:var(--muted); }.notice-copy small { font-size:12px; }
.notice-copy i { display:inline-block; margin-inline-start:7px; vertical-align:middle; width:6px; height:6px; border-radius:50%; background:var(--accent); }
.notice-arrow { width:14px; margin-inline-start:auto; color:var(--muted); }
.notice-message { padding:18px; }
@media(max-width:1050px) { .notice-trigger { gap:4px; padding-inline:8px; }.notice-trigger span { display:none; } }
</style>
