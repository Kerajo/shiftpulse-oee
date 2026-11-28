const assert = require('node:assert/strict')
const { execFile } = require('node:child_process')
const { resolve } = require('node:path')
const { parseArgs, promisify } = require('node:util')
const { chromium } = require('playwright-core')

const { values } = parseArgs({ options: { project: { type: 'string' } } })
const composeProject = values.project ?? process.env.COMPOSE_PROJECT_NAME
assert(composeProject, 'Specify the test stack with --project or COMPOSE_PROJECT_NAME.')

const root = resolve(__dirname, '../..')
const exec = promisify(execFile)
const compose = (...args) =>
  exec('docker', ['compose', '-p', composeProject, ...args], { cwd: root, timeout: 120_000 })

const shiftPath = '/api/shifts/TPA-01/S01'

async function clickAndRead(page, control, path, method) {
  const [response] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === path && r.request().method() === method),
    control.click(),
  ])
  assert.equal(response.status(), 200, method + ' ' + path)
  return response.json()
}

async function requestReason(page, record, category, message, note) {
  const card = page.getByRole('region', { name: /^Остановка / })
  await card.getByText(message, { exact: true }).waitFor()
  await card.getByText(note, { exact: true }).waitFor()
  const action = card.getByRole('button', { name: /Предложить причину|Повторить разбор/ })
  if (!await action.isVisible()) await card.getByText('Подробности разбора', { exact: true }).click()
  const [suggestion, refreshed] = await Promise.all([
    clickAndRead(page, action, shiftPath + '/stops/' + record + '/suggestion', 'POST'),
    page.waitForResponse(r => new URL(r.url()).pathname === shiftPath),
  ])
  const summary = await refreshed.json()
  const pending = summary.stops.filter(stop => !stop.decision)
  const pendingMinutes = pending.reduce((minutes, stop) => minutes + stop.duration_seconds / 60, 0)
  assert.equal(summary.minutes_by_category.unclassified, pendingMinutes)
  if (pending.length) {
    await page.getByRole('button', { name: 'Разобрать остановку' }).waitFor()
    const progress = await page.locator('.review-progress').innerText()
    assert.ok(progress.includes(pending.length + ' останов') && progress.includes(pendingMinutes + ' мин'))
  }
  assert.equal(suggestion.category, category)
  assert.ok(suggestion.model, 'The backend must identify a model that returned a suggestion.')
  const cardText = await card.innerText()
  assert.ok(!cardText.includes(suggestion.model) && !cardText.includes(record))
  const explanation = card.locator('.reason-explanation')
  const decision = summary.stops.find(stop => stop.record_id === record).decision
  if (decision && decision !== category && !await explanation.isVisible()) {
    await card.getByText('Подробности разбора', { exact: true }).click()
  }
  await explanation.waitFor()
  const visibleReason = (await explanation.innerText()).trim()
  assert.ok(visibleReason.length > 0 && suggestion.explanation.includes(visibleReason))
  return suggestion.model
}

async function saveCategory(page, record, category, confirmSuggestion = false) {
  const card = page.getByRole('region', { name: /^Остановка / })
  const confirm = card.getByRole('button', { name: 'Подтвердить причину', exact: true })
  let submit = confirm
  if (!confirmSuggestion || !await confirm.isVisible()) {
    await card.getByRole('button', { name: /Изменить причину|Выбрать другую причину|Выбрать вручную/ }).click()
    await card.getByRole('combobox', { name: 'Причина остановки' }).selectOption(category)
    submit = card.getByRole('button', { name: 'Сохранить', exact: true })
  }
  const [result, refreshed] = await Promise.all([
    clickAndRead(page, submit, shiftPath + '/stops/' + record + '/decision', 'PUT'),
    page.waitForResponse(r => new URL(r.url()).pathname === shiftPath),
  ])
  assert.equal(result.decision, category)
  const summary = await refreshed.json()
  assert.equal(summary.stops.find(stop => stop.record_id === record).decision, category)
  const minutes = summary.stops.filter(stop => stop.decision === category)
    .reduce((total, stop) => total + stop.duration_seconds / 60, 0)
  assert.equal(summary.minutes_by_category[category], minutes)
  await card.getByText('Решение сохранено.').waitFor()
}

async function assertFits(page, width) {
  await page.setViewportSize({ width, height: 900 })
  const actual = await page.evaluate(() => document.documentElement.scrollWidth)
  assert.ok(actual <= width, 'Viewport ' + width + 'px scrolls horizontally to ' + actual + 'px')
}

async function checkStateKey(page, trackSelector, keySelector) {
  await page.mouse.move(0, 0)
  const fills = {}
  for (const state of ['RUN', 'STOP', 'BREAK']) {
    const paint = element => {
      const { backgroundColor, backgroundImage } = getComputedStyle(element)
      return [backgroundColor, backgroundImage]
    }
    const segment = await page.locator(trackSelector + ' .' + state).first().evaluate(paint)
    const legend = await page.locator(keySelector + ' .' + state).evaluate(paint)
    assert.deepEqual(segment, legend, 'Legend must match ' + state + ' intervals')
    fills[state] = segment
  }
  assert.equal(fills.RUN[1], 'none')
  assert.equal(fills.STOP[1], 'none')
  assert.notEqual(fills.RUN[0], fills.STOP[0])
  const [red, green, blue] = fills.STOP[0].match(/\d+/g).map(Number)
  assert.ok(red > green && red > blue, 'Downtime should have a red fill')
  assert.match(fills.BREAK[1], /repeating-linear-gradient/)
  return fills
}

async function checkAmbiguousAndFailedSuggestions(page, origin) {
  const record = 'S01-D0'
  const url = origin + shiftPath + '/stops/' + record
  const detail = await (await page.request.get(url)).json()
  const note = 'Ждал сырьё. Гранулу подвезли к концу остановки.'
  await page.route(url, route => route.fulfill({ json: {
    ...detail, decision: null, suggestion: null, notes: [{ ...detail.notes[0], comment: note }],
  } }), { times: 1 })
  await page.goto(origin + '/?stop=' + record)
  const card = page.getByRole('region', { name: /^Остановка 09:40/ })
  await card.getByText(note, { exact: true }).waitFor()
  const clarification = {
    status: 'ok', category: null, needs_clarification: true, provider: 'openai', model: 'qa-fixture-model',
    explanation: 'Станок зарегистрировал падение давления, а мастер указал ожидание сырья.',
  }
  await page.route(url + '/suggestion', route => route.fulfill({ json: clarification }), { times: 1 })
  await card.getByRole('button', { name: 'Предложить причину', exact: true }).click()
  await card.getByText('Нужно уточнение', { exact: true }).waitFor()
  await card.getByText(/Что помешало возобновить работу станка до 10:10\?/).waitFor()
  await card.getByRole('button', { name: 'Выбрать вручную', exact: true }).waitFor()
  assert.equal(await card.getByRole('button', { name: 'Подтвердить причину' }).count(), 0)
  assert.ok(!(await card.innerText()).includes(clarification.model))

  await page.route(url + '/suggestion', route => route.fulfill({ json: {
    status: 'error', category: null, needs_clarification: false,
    explanation: 'Проверьте настройку API-ключа OpenAI на сервере.',
  } }), { times: 1 })
  await card.getByText('Подробности разбора', { exact: true }).click()
  await card.getByRole('button', { name: 'Повторить разбор', exact: true }).click()
  await card.getByText('Подсказка недоступна', { exact: true }).waitFor()
  assert.doesNotMatch(await card.innerText(), /API-ключ|OpenAI|S01-D0/)
  await card.getByRole('button', { name: 'Выбрать вручную', exact: true }).click()
  await card.getByRole('combobox', { name: 'Причина остановки' }).waitFor()
  await card.getByRole('button', { name: 'Отмена' }).click()
}

async function reviewShift(page, origin) {
  await page.route(origin + shiftPath, route => route.fulfill({
    status: 503, json: { detail: 'Тестовая задержка подключения к API' },
  }), { times: 1 })
  await page.goto(origin)
  await page.getByRole('alert').getByText('Тестовая задержка подключения к API').waitFor()
  await page.getByRole('button', { name: 'Повторить', exact: true }).click()
  const oee = page.getByText(/^76\s*%$/).first()
  await oee.waitFor()
  const importPath = '/api/import/s01'
  assert.equal(await page.getByRole('button', { name: /Импортировать S01/ }).count(), 0)
  await page.getByRole('link', { name: 'Демонстрация', exact: true }).click()
  await page.route(origin + importPath, route => route.fulfill({
    status: 503, json: { detail: 'Тестовый отказ импорта смены' },
  }), { times: 1 })
  await page.getByRole('button', { name: /Импортировать S01/ }).click()
  const alert = page.getByRole('alert')
  await alert.getByText('Тестовый отказ импорта смены').waitFor()
  await page.getByRole('heading', { name: 'Демонстрация S01' }).waitFor()
  const summary = await clickAndRead(page, alert.getByRole('button', { name: 'Повторить' }), importPath, 'POST')
  await page.getByRole('status').filter({ hasText: 'Данные S01 обновлены' }).waitFor()
  assert.equal(summary.good, 1368)
  assert.ok(Math.abs(summary.oee - 0.76) < 1e-8)
  await oee.waitFor()
  const formulas = page.getByText('Формулы и исходные данные', { exact: true })
  await formulas.click()
  await page.getByText(/400 мин ÷ 450 мин = 88,89\s*%/).waitFor()
  await formulas.click()

  await page.getByRole('button', { name: /^Простой 14:00/ }).press('Enter')
  const model = await requestReason(page, 'S01-D2', 'material', 'Нижний уровень в бункере',
    'Гранулу подвезли только к концу остановки.')
  await saveCategory(page, 'S01-D2', 'material', true)

  await page.getByRole('button', { name: /^09:40/ }).click()
  await requestReason(page, 'S01-D0', 'breakdown', 'Зафиксировано падение давления в контуре',
    'Устранили течь, после проверки запустились.')
  await saveCategory(page, 'S01-D0', 'breakdown', true)
  await saveCategory(page, 'S01-D0', 'other')

  const [updated] = await Promise.all([
    page.waitForResponse(r => new URL(r.url()).pathname === shiftPath),
    page.reload(),
  ])
  const persisted = await updated.json()
  assert.equal(persisted.minutes_by_category.other, 30)
  assert.equal(persisted.minutes_by_category.material, 20)
  assert.equal(persisted.downtime_seconds, 3000)
  assert.equal(persisted.oee, summary.oee)
  await page.getByText('Все остановки разобраны', { exact: true }).waitFor()
  const card = page.getByRole('region', { name: /^Остановка 09:40/ })
  await card.getByText(/Подтверждённая причина\s*—\s*иное/i).waitFor()
  await card.getByText('Подробности разбора', { exact: true }).click()
  await card.getByText(/Подсказка по записям\s*—\s*поломка/i).waitFor()
  await assertFits(page, 320)
  await page.getByRole('button', { name: /^Простой 14:00/ }).click()
  await page.getByRole('heading', { name: /^Остановка 14:00/ }).waitFor()
  return model
}

const startPath = '/api/runs/start'

function startControl(page) {
  return page.getByRole('button', { name: /^Запустить (эмулятор|ещё раз)$/ })
}

async function nextCycleUpdate(page, runId, after = 0) {
  const response = await page.waitForResponse(async result => {
    if (new URL(result.url()).pathname !== '/api/runs/' + runId || result.status() !== 200) return false
    const { snapshot, events } = await result.json()
    return !snapshot.finished && events.some(event => event.type === 'cycle_completed' && event.seq > after)
  })
  return response.json()
}

async function startFromTwoTabs(page, observer, origin) {
  let arrived = 0
  let release
  const gate = new Promise(resolveGate => { release = resolveGate })
  const holdStart = async route => {
    if (++arrived === 2) release()
    await gate
    await route.continue()
  }
  // Wait until both tabs have sent a real click before allowing either request through.
  await Promise.all([page, observer].map(tab => tab.route(origin + startPath, holdStart)))
  try {
    const [first, concurrent] = await Promise.all([page, observer].map(tab =>
      clickAndRead(tab, startControl(tab), startPath, 'POST')))
    assert.ok(first.run_id)
    assert.equal(first.web_managed, true)
    assert.equal(first.finished, false)
    assert.equal(concurrent.run_id, first.run_id, 'Concurrent starts must join the same run')
    return first.run_id
  } finally {
    release()
    await Promise.all([page, observer].map(tab => tab.unroute(origin + startPath, holdStart)))
  }
}

async function watchReplay(page, origin, model) {
  const shiftFills = await checkStateKey(page, '.timeline', '.legend')
  await page.getByRole('link', { name: 'Демонстрация', exact: true }).click()
  await page.getByRole('heading', { name: 'Демонстрация S01' }).waitFor()
  const technical = page.getByText('Технические сведения', { exact: true })
  await technical.click()
  await page.getByText(model, { exact: true }).waitFor()
  await technical.click()
  const observer = await page.context().browser().newPage({ locale: 'ru-RU' })
  let runId
  try {
    await observer.goto(origin + '/?view=live')
    runId = await startFromTwoTabs(page, observer, origin)
    const [first, shared] = await Promise.all([page, observer].map(tab => nextCycleUpdate(tab, runId)))
    assert.ok(first.snapshot.produced > 0 && first.snapshot.produced < 1440)
    assert.equal(shared.snapshot.run_id, runId)
    await observer.getByRole('table').getByText(/^Цикл\s+\d/).first().waitFor()
    await page.reload()
    const resumed = await nextCycleUpdate(page, runId, first.next_after)
    assert.ok(resumed.snapshot.cycles > first.snapshot.cycles, 'The same run must advance across a reload')
    assert.equal(resumed.snapshot.run_id, runId)
    await page.getByRole('table').getByText(/^Цикл\s+\d/).first().waitFor()
    await page.waitForFunction(() => {
      const progress = Number(document.querySelector('[role="progressbar"]')?.getAttribute('aria-valuenow'))
      return progress > 0 && progress < 100
    })
  } finally {
    await observer.close()
  }
  await page.getByText('Прогон завершён', { exact: true }).waitFor({ timeout: 210_000 })
  const final = await (await page.request.get(origin + '/api/runs/' + runId + '?after=0')).json()
  assert.equal(final.snapshot.finished, true)
  assert.deepEqual([final.snapshot.cycles, final.snapshot.produced, final.snapshot.downtime_seconds], [720, 1440, 3000])
  assert.deepEqual(final.events.map(event => event.seq), Array.from({ length: 728 }, (_, index) => index + 1))
  assert.equal(final.events.at(-1).type, 'shift_finished')
  assert.equal(await page.getByRole('progressbar').getAttribute('aria-valuenow'), '100')
  assert.deepEqual(await checkStateKey(page, '.progress-track', '.track-key'), shiftFills)
  await page.getByText(/^1\s440\s*шт\.$/).first().waitFor()
  const feed = page.getByRole('table')
  const filters = page.getByRole('group', { name: 'Тип событий' })
  await filters.getByRole('button', { name: 'Состояния', exact: true }).click()
  for (const start of ['09:40:00', '14:00:00']) {
    await feed.getByRole('row').filter({ hasText: start }).filter({ hasText: 'Простой' }).waitFor()
  }
  await filters.getByRole('button', { name: 'Выпуск', exact: true }).click()
  await feed.getByText('Цикл 720', { exact: true }).waitFor()
  await page.getByRole('button', { name: 'Раньше', exact: true }).click()
  await feed.getByText('Цикл 720', { exact: true }).waitFor({ state: 'hidden' })
  await page.getByRole('button', { name: 'Позже', exact: true }).click()
  await feed.getByText('Цикл 720', { exact: true }).waitFor()
  await assertFits(page, 320)
  const again = page.getByRole('button', { name: 'Запустить ещё раз', exact: true })
  const next = await clickAndRead(page, again, startPath, 'POST')
  assert.notEqual(next.run_id, runId)
  assert.equal(next.finished, false)
  const restarted = await nextCycleUpdate(page, next.run_id)
  assert.ok(restarted.snapshot.cycles > 0 && restarted.snapshot.cycles < 720)
  await page.getByRole('link', { name: 'Обзор смены', exact: true }).click()
  await page.getByRole('heading', { name: 'Обзор смены S01' }).waitFor()
  await page.goBack()
  await page.getByRole('heading', { name: 'Демонстрация S01' }).waitFor()
  await page.goForward()
  await page.getByRole('heading', { name: /^Остановка 14:00/ }).waitFor()
}

async function main() {
  const { stdout } = await compose('port', 'web', '8080')
  const address = stdout.trim()
  assert.match(address, /^127\.0\.0\.1:\d+$/, 'Expected a local web service for the test stack.')
  const browser = await chromium.launch({ channel: process.env.OEE_BROWSER_CHANNEL || undefined })
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, locale: 'ru-RU' })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    const model = await reviewShift(page, 'http://' + address)
    await watchReplay(page, 'http://' + address, model)
    await checkAmbiguousAndFailedSuggestions(page, 'http://' + address)
    assert.deepEqual(errors, [])
    console.log('Passed: demo import, operator review, pending minutes, saved decisions, mobile, concurrent replay starts, live events, reload, completed run, restart, clarification and manual fallback.')
  } finally {
    await browser.close()
  }
}

main().catch(error => {
  console.error(error)
  process.exitCode = 1
})
