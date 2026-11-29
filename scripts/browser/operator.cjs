const assert = require('node:assert/strict')
const { execFile } = require('node:child_process')
const { resolve } = require('node:path')
const { parseArgs, promisify } = require('node:util')
const { chromium } = require('playwright-core')
const { checkShiftReport } = require('./shift-report.cjs')
const { checkReplayHistory } = require('./replay-history.cjs')
const { checkOverviewAnalysis, checkShiftNavigation } = require('./overview-analysis.cjs')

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
  await card.getByRole('button', { name: 'Сравниваем записи…' }).waitFor({ state: 'hidden' })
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
    assert.equal(await page.getByRole('button', { name: 'Разобрать остановку' }).count(), 0)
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
    const dialog = page.getByRole('dialog')
    const labels = { breakdown: 'Поломка', changeover: 'Переналадка', material: 'Ожидание сырья', other: 'Иное' }
    await dialog.getByRole('radio', { name: labels[category], exact: true }).check()
    submit = dialog.getByRole('button', { name: 'Сохранить', exact: true })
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

async function checkReviewToggle(card, content) {
  const toggle = card.getByRole('button', { name: 'Подробности разбора', exact: true })
  assert.equal(await content.isVisible(), false)
  // Measure the disclosure independently of the card's initial entrance.
  await toggle.evaluate(async button => {
    const entries = []
    for (let element = button; element; element = element.parentElement) {
      entries.push(...element.getAnimations().map(animation => animation.finished))
    }
    await Promise.allSettled(entries)
  })
  await toggle.scrollIntoViewIfNeeded()
  await toggle.focus()
  const position = () => toggle.evaluate(el => {
    const { x, y } = el.getBoundingClientRect()
    return { x, y, documentX: x + window.scrollX, documentY: y + window.scrollY }
  })
  const before = await position()
  for (const [key, open] of [['Enter', true], ['Space', false]]) {
    await toggle.press(key)
    await content.waitFor({ state: open ? 'visible' : 'hidden' })
    assert.equal(await toggle.getAttribute('aria-expanded'), String(open))
    assert.equal(await toggle.evaluate(el => el === document.activeElement), true)
    const after = await position()
    for (const axis of Object.keys(before)) {
      assert.ok(Math.abs(after[axis] - before[axis]) <= 1,
        `Toggling review details with ${key} moved ${axis} from ${before[axis]} to ${after[axis]}`)
    }
  }
}

function stopJournal(page) {
  return page.getByRole('region', { name: /^Журнал остановок/ })
}

async function captureStopMotion(page, update) {
  // Observe real browser frames across Vue updates, including asynchronous API responses.
  const recorder = await page.evaluateHandle(() => {
    const seen = new Set(document.getAnimations())
    const reveals = new Set()
    const moved = new Set()
    let frame
    function sample() {
      for (const animation of document.getAnimations()) {
        const effect = animation.effect
        const target = effect?.target
        if (!target?.closest('.stop-grid') || seen.has(animation)) continue
        seen.add(animation)
        const frames = effect.getKeyframes()
        if (target.matches('.stop-grid, .stop-card, .stop-log, h2, .table-link') &&
            frames.some(step => 'transform' in step || 'height' in step || 'width' in step)) moved.add(target.tagName)
        if (Number(frames[0]?.opacity) < Number(frames.at(-1)?.opacity)) {
          if (target.matches('.reason-content')) reveals.add('reason')
          if (target.matches('.source-entry')) reveals.add('source')
          if (target.matches('.stop-log tbody tr')) reveals.add('row')
        }
      }
      frame = requestAnimationFrame(sample)
    }
    sample()
    return () => { cancelAnimationFrame(frame); return { reveals: [...reveals], moved: [...moved] } }
  })
  let observed
  try {
    await update()
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  } finally {
    observed = await recorder.evaluate(stop => stop())
    await recorder.dispose()
  }
  assert.deepEqual(observed.moved, [], 'The journal, stop card and focus targets should remain stationary')
  return observed.reveals
}

async function reviewAppearance(page) {
  const journal = stopJournal(page)
  const card = page.getByRole('region', { name: /^Остановка / })
  const selected = journal.locator('tr.selected-row button[aria-pressed="true"]')
  assert.equal(await selected.count(), 1)
  assert.deepEqual((await journal.getByRole('columnheader').allTextContents()).slice(0, 4),
    ['Код', 'Время', 'Мин', 'Разбор причины'])
  assert.deepEqual(await journal.locator('tbody tr td:first-child').allTextContents(), ['S01-D0', 'S01-D2'])
  assert.deepEqual(await card.locator('.sources h3').allTextContents(), ['Сообщение станка', 'Заметка мастера'])
  assert.equal(await card.locator('.sources h3 svg').count(), 2)
  assert.equal(await card.locator('.reason-summary ~ .sources').count(), 1)
  const appearance = element => {
    const style = getComputedStyle(element)
    return [style.fontFamily, style.fontSize, style.fontWeight, style.lineHeight, style.borderRadius]
  }
  return Promise.all([selected, card.locator('.reason-heading'), card.locator('.source-entry p').first(),
    card.locator('.source-entry time').first()].map(element => element.evaluate(appearance)))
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
  const summary = await (await page.request.get(origin + shiftPath)).json()
  const stop = summary.stops.find(item => item.record_id === record)
  // Очередь анализа берёт остановки из сводки. Предыдущий сценарий уже подтвердил эту остановку.
  if (stop.decision) {
    const minutes = stop.duration_seconds / 60
    summary.minutes_by_category[stop.decision] -= minutes
    summary.minutes_by_category.unclassified += minutes
  }
  Object.assign(stop, { category: null, decision: null, suggested_category: null, needs_clarification: false })
  await page.route(origin + shiftPath, route => route.fulfill({ json: summary }))
  let suggestion = null
  await page.route(url, route => route.fulfill({ json: {
    ...detail, decision: null, suggestion, notes: [{ ...detail.notes[0], comment: note }],
  } }))
  const clarification = {
    status: 'ok', category: null, needs_clarification: true, provider: 'openai', model: 'qa-fixture-model',
    explanation: 'Станок зарегистрировал падение давления, а мастер указал ожидание сырья.',
  }
  await page.route(url + '/suggestion?reuse=true', route => {
    suggestion = clarification
    stop.needs_clarification = true
    return route.fulfill({ json: suggestion })
  }, { times: 1 })
  await page.goto(origin + '/?stop=' + record)
  const card = page.getByRole('region', { name: /^Остановка 09:40/ })
  await card.getByText(note, { exact: true }).waitFor()
  await card.getByText('Нужно уточнение', { exact: true }).waitFor()
  await card.getByText(/Что помешало возобновить работу станка до 10:10\?/).waitFor()
  await card.getByRole('button', { name: 'Выбрать вручную', exact: true }).waitFor()
  assert.equal(await card.getByRole('button', { name: 'Подтвердить причину' }).count(), 0)
  assert.ok(!(await card.innerText()).includes(clarification.model))

  await page.route(url + '/suggestion', route => {
    suggestion = { status: 'error', category: null, needs_clarification: false,
      explanation: 'Проверьте настройку API-ключа OpenAI на сервере.' }
    stop.needs_clarification = false
    return route.fulfill({ json: suggestion })
  }, { times: 1 })
  await card.getByText('Подробности разбора', { exact: true }).click()
  await card.getByRole('button', { name: 'Повторить разбор', exact: true }).click()
  await card.getByText('Подсказка недоступна', { exact: true }).waitFor()
  assert.doesNotMatch(await card.innerText(), /API-ключ|OpenAI|S01-D0/)
  // The suggestion appears before its shift-summary refresh completes and enables the actions.
  const edit = card.getByRole('button', { name: 'Выбрать вручную', exact: true, disabled: false })
  await edit.waitFor()
  const dialog = page.getByRole('dialog')
  for (const closeVia of ['Escape', 'Отмена']) {
    await edit.press('Enter')
    const options = dialog.getByRole('radio')
    await options.first().waitFor()
    assert.equal(await options.count(), 4)
    const selected = dialog.getByRole('radio', { checked: true })
    const category = await selected.count() ? selected : options.first()
    assert.equal(await category.evaluate(el => el === document.activeElement), true)
    if (closeVia === 'Escape') await category.press('Escape')
    else await dialog.getByRole('button', { name: 'Отмена' }).click()
    await dialog.waitFor({ state: 'hidden' })
    assert.equal(await edit.evaluate(el => el === document.activeElement), true)
  }
}

async function reviewShift(page, origin) {
  await page.route(origin + shiftPath, route => route.fulfill({
    status: 503, json: { detail: 'Тестовая задержка подключения к API' },
  }), { times: 1 })
  await page.goto(origin)
  await page.getByRole('alert').getByText('Тестовая задержка подключения к API').waitFor()
  const summary = await clickAndRead(page, page.getByRole('button', { name: 'Повторить', exact: true }), shiftPath, 'GET')
  const oee = page.getByText(/^76\s*%$/).first()
  await oee.waitFor()
  assert.equal(await page.getByRole('navigation', { name: 'Разделы обзора смены' }).count(), 0)
  await page.getByRole('link', { name: 'Демонстрация', exact: true }).click()
  await page.getByRole('heading', { name: 'Демонстрация S01' }).waitFor()
  assert.equal(await page.getByRole('button', { name: /Импортировать S01/ }).count(), 0)
  await page.getByRole('link', { name: 'Обзор смены', exact: true }).click()
  assert.equal(summary.good, 1368)
  assert.ok(Math.abs(summary.oee - 0.76) < 1e-8)
  await oee.waitFor()
  const formulas = page.getByText('Формулы и исходные данные', { exact: true })
  const cards = page.locator('.overview-grid > .metric')
  const heights = () => cards.evaluateAll(items => items.map(el => el.offsetHeight))
  const [closedHeight, ...neighborHeights] = await heights()
  assert.ok(neighborHeights.every(height => Math.abs(height - closedHeight) <= 1),
    'Collapsed desktop KPI cards must share the same height')
  await formulas.click()
  await page.locator('.duration-values').filter({ hasText: /450 мин.*27\s000 с.*7,5 ч/ }).waitFor()
  await page.getByText('Станок работал 400 из 450 плановых минут.').waitFor()
  assert.equal(await page.locator('.calculation-grid .calc-tile').count(), 7)
  await page.getByText(/360 мин по нормативу ÷ 400 мин работы ≈ 90\s*%/).waitFor()
  await page.locator('.calculation .disclosure-body').evaluate(async el => {
    await Promise.allSettled(el.getAnimations().map(animation => animation.finished))
  })
  const [expandedHeight, ...expandedNeighbors] = await heights()
  assert.ok(expandedHeight > closedHeight)
  assert.deepEqual(expandedNeighbors, neighborHeights, 'Opening OEE formulas resized a neighboring KPI')
  const collapse = await formulas.evaluate(async button => {
    const panel = document.getElementById(button.getAttribute('aria-controls'))
    const expanded = panel.offsetHeight
    button.click()
    await new Promise(requestAnimationFrame)
    const transition = panel.getAnimations().find(animation => animation.transitionProperty === 'grid-template-rows')
    if (!transition) throw new Error('Missing formula collapse transition')
    transition.currentTime = transition.effect.getComputedTiming().duration / 2
    const middle = panel.offsetHeight
    await transition.finished
    return { expanded, middle, closed: panel.offsetHeight }
  })
  assert.ok(collapse.expanded > collapse.middle && collapse.middle > 0 && collapse.closed === 0,
    'Formula cards should remain in the panel while it collapses')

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
  await card.getByRole('heading', { name: /Иное\s*Подтверждено/i }).waitFor()
  const priorSuggestion = card.getByText(/Подсказка по записям\s*—\s*поломка/i)
  await checkReviewToggle(card, priorSuggestion)
  const switching = await captureStopMotion(page, async () => {
    await stopJournal(page).getByRole('button', { name: /^14:00/ }).press('Enter')
    const heading = page.getByRole('heading', { name: /^Остановка 14:00/ })
    await heading.waitFor()
    assert.equal(await heading.evaluate(el => el === document.activeElement), true)
  })
  assert.ok(switching.includes('reason') && switching.includes('source'),
    'Missing overview reveal on selection. Observed: ' + switching.join(', '))
  await stopJournal(page).getByRole('button', { name: /^09:40/ }).press('Enter')
  await card.waitFor()
  await assertFits(page, 320)
  await checkReviewToggle(card, priorSuggestion)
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

async function checkLiveUpdatesStayStill(page) {
  const readings = await page.locator('.run-metrics').evaluate(async metrics => {
    const cycles = metrics.querySelectorAll('dd')[1]
    const initial = cycles.textContent
    const deadline = performance.now() + 10_000
    const colored = new Set()
    do {
      await new Promise(requestAnimationFrame)
      for (const animation of document.getAnimations()) {
        const target = animation.effect?.target
        if (target?.closest('.run-metrics, .replay-overview, .feed-scroll tbody') &&
          animation.effect.getKeyframes().some(frame => 'backgroundColor' in frame || 'background' in frame)) {
          colored.add(target.tagName)
        }
      }
    } while (cycles.textContent === initial && performance.now() < deadline)
    return { before: initial, after: cycles.textContent, colored: [...colored] }
  })
  assert.notEqual(readings.before, readings.after, 'Expected another live cycle while observing updates')
  assert.deepEqual(readings.colored, [], 'A live metric or event flashed when new data arrived')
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

async function checkLiveScrollAnchor(page) {
  const viewport = page.locator('.feed-scroll')
  await page.waitForFunction(() => {
    const feed = document.querySelector('.feed-scroll')
    return feed && feed.scrollHeight > feed.clientHeight * 2
  })
  const anchor = await viewport.evaluate(feed => {
    feed.scrollTop = feed.clientHeight / 2
    const rows = [...feed.querySelectorAll('tbody tr')]
    const headerBottom = feed.querySelector('th').getBoundingClientRect().bottom
    const row = rows.find(item => item.getBoundingClientRect().top >= headerBottom)
    return { text: row.innerText, offset: row.getBoundingClientRect().top - feed.getBoundingClientRect().top,
      latest: rows[0].innerText }
  })
  await page.waitForFunction(latest =>
    document.querySelector('.feed-scroll tbody tr').innerText !== latest, anchor.latest)
  const offset = await viewport.evaluate((feed, text) => {
    const row = [...feed.querySelectorAll('tbody tr')].find(item => item.innerText === text)
    return row.getBoundingClientRect().top - feed.getBoundingClientRect().top
  }, anchor.text)
  assert.ok(Math.abs(offset - anchor.offset) < 2, 'New events must preserve the position of the row being read')
}

async function checkFinishedFeed(page) {
  const viewport = page.locator('.feed-scroll')
  const rows = viewport.locator('tbody tr')
  assert.equal(await rows.count(), 720)
  assert.match(await rows.first().innerText(), /Цикл 720\b/)
  assert.match(await rows.last().innerText(), /Цикл 1\b/)
  assert.equal(await viewport.getAttribute('tabindex'), '0')
  await viewport.press('End')
  await page.waitForFunction(() => {
    const feed = document.querySelector('.feed-scroll')
    return feed.scrollTop > 0 && feed.scrollHeight - feed.scrollTop - feed.clientHeight < 2
  })
  const geometry = await viewport.evaluate(feed => {
    const top = feed.getBoundingClientRect().top
    return { headerOffset: feed.querySelector('th').getBoundingClientRect().top - top,
      lastBottom: feed.querySelector('tbody tr:last-child').getBoundingClientRect().bottom - top,
      height: feed.clientHeight }
  })
  assert.ok(Math.abs(geometry.headerOffset) < 2, 'Column headings must remain visible while scrolling')
  assert.ok(Math.abs(geometry.lastBottom - geometry.height) < 2, 'The first cycle must be reachable')
  await viewport.press('Home')
  await page.waitForFunction(() => document.querySelector('.feed-scroll').scrollTop === 0)
}

async function checkStopFeed(page, origin, runId, overviewAppearance) {
  const filters = page.getByRole('group', { name: 'Тип событий' })
  await filters.getByRole('button', { name: 'Разбор остановок', exact: true }).click()
  const feed = page.locator('.feed-scroll')
  const journal = stopJournal(page)
  await feed.locator('tr[data-kind="analysis_result"]').nth(1).waitFor()
  const updates = await (await page.request.get(origin + '/api/runs/' + runId + '?after=728')).json()
  assert.equal(updates.diagnostics_pending, false)
  assert.deepEqual(updates.events, [])
  assert.equal(updates.diagnostics.length, 8)
  assert.equal(new Set(updates.diagnostics.map(event => event.id)).size, 8)
  for (const [id, time, category, message, note] of [
    ['S01-D0', '09:40:07', 'breakdown', 'Зафиксировано падение давления в контуре', 'Устранили течь, после проверки запустились.'],
    ['S01-D2', '14:00:07', 'material', 'Нижний уровень в бункере', 'Гранулу подвезли только к концу остановки.'],
  ]) {
    const diagnostics = updates.diagnostics.filter(event => event.stop_id === id)
    assert.deepEqual(diagnostics.map(event => event.type), ['machine_message', 'master_note', 'analysis_started', 'analysis_result'])
    const rows = feed.locator('tr[data-stop-id="' + id + '"]')
    await rows.filter({ hasText: message }).filter({ hasText: time }).waitFor()
    await rows.filter({ hasText: note }).first().waitFor()
    assert.equal(diagnostics[3].suggestion.status, 'ok')
    assert.equal(diagnostics[3].suggestion.category, category)
    assert.ok(diagnostics[3].suggestion.model)
    if (process.env.OEE_CLASSIFIER) assert.equal(diagnostics[3].suggestion.provider, process.env.OEE_CLASSIFIER)
    const start = time.slice(0, 5)
    const select = journal.getByRole('button', { name: new RegExp('^' + start) })
    await select.press('Enter')
    const card = page.getByRole('region', { name: new RegExp('^Остановка ' + start) })
    await card.getByRole('heading', { name: /Вероятная причина$/ }).waitFor()
    assert.equal(await select.getAttribute('aria-pressed'), 'true')
    assert.equal(await card.locator('h2').evaluate(heading => heading === document.activeElement), true)
    await card.locator('.source-entry').filter({ hasText: message }).getByText(time, { exact: true }).waitFor()
    await card.locator('.sources').getByText(note, { exact: true }).waitFor()
    assert.ok((await card.locator('.reason-explanation').innerText()).trim())
    assert.deepEqual(await reviewAppearance(page), overviewAppearance)
  }
  const reviewCount = await feed.locator('tbody tr').count()
  assert.equal(reviewCount, updates.diagnostics.length + 2)
  await filters.getByRole('button', { name: 'Все', exact: true }).click()
  assert.equal(await feed.locator('tbody tr').count(), updates.next_after + updates.diagnostics.length)
}

async function checkDelayedAnalysis(browser, origin, final) {
  const page = await browser.newPage({ locale: 'ru-RU', reducedMotion: 'no-preference', viewport: { width: 390, height: 844 } })
  const { run_id: id } = final.snapshot
  const machine = final.diagnostics.find(event => event.stop_id === 'S01-D0' && event.type === 'machine_message')
  const stopTime = machine.occurred_at.replace('09:40:07', '09:40:00')
  const eventsAtStop = final.events.filter(event => Date.parse(event.occurred_at) <= Date.parse(stopTime))
  let snapshot = { ...final.snapshot, finished: false, state: 'STOP', cycles: 180, produced: 360,
    occurred_at: stopTime, as_of: machine.occurred_at.replace('09:40:07', '09:45:00'), downtime_seconds: 300 }
  let events = eventsAtStop
  let diagnostics = [machine]
  let pending = true
  let releaseHistory
  let releaseSummary
  const firstHistory = new Promise(resolve => { releaseHistory = resolve })
  const firstSummary = new Promise(resolve => { releaseSummary = resolve })
  try {
    await page.route(origin + shiftPath, async route => { await firstSummary; await route.continue() })
    await page.route(origin + '/api/runs/latest', route => route.fulfill({ json: snapshot }))
    await page.route(origin + '/api/runs/' + id + '?*', async route => {
      await firstHistory
      const after = Number(new URL(route.request().url()).searchParams.get('after'))
      return route.fulfill({ json: { snapshot, events: events.filter(event => event.seq > after),
        next_after: events.at(-1).seq, diagnostics, diagnostics_pending: pending } })
    })
    await Promise.all([
      page.waitForRequest(request => new URL(request.url()).pathname === '/api/runs/' + id),
      page.goto(origin + '/?view=live'),
    ])
    await page.getByRole('heading', { name: 'Демонстрация S01' }).waitFor()
    await page.evaluate(() => document.fonts.ready)
    const headerBottom = () => page.locator('.page-heading').evaluate(el => el.getBoundingClientRect().bottom)
    const initialBottom = await headerBottom()
    releaseSummary()
    await page.locator('.page-meta').getByText(/Изделие/).waitFor()
    assert.ok(Math.abs(await headerBottom() - initialBottom) <= 1,
      'Loading shift metadata pushed down the demonstration on mobile')
    assert.equal(await startControl(page).isVisible(), false, 'Show loading until the run history is ready')
    assert.equal(await page.locator('.run-metrics dd').filter({ hasText: /^180$/ }).isVisible(), false,
      'Showing the snapshot before its journal gives the viewer a partial run')
    const hydration = await captureStopMotion(page, async () => {
      releaseHistory()
      await page.locator('.stop-card .source-entry').first().waitFor()
    })
    assert.deepEqual(hydration, [], 'Opening an existing run should paint its stop review immediately')
    await page.getByRole('button', { name: 'Разбор остановок', exact: true }).click()
    const feed = page.locator('.feed-scroll')
    const journal = stopJournal(page)
    const card = page.getByRole('region', { name: /^Остановка / })
    await feed.locator('[data-kind="machine_message"]').getByText(machine.text, { exact: true }).waitFor()
    assert.equal(await feed.locator('[data-kind="master_note"], [data-kind="analysis_result"]').count(), 0)
    assert.equal(await journal.getByRole('button').count(), 1)
    await journal.getByRole('button', { name: /09:40/ }).press('Enter')
    await card.getByRole('heading', { name: 'Ожидаем заметку мастера' }).waitFor()
    assert.equal(await card.locator('.stop-duration').innerText(), '5 мин')
    await card.locator('.sources').getByText(machine.text, { exact: true }).waitFor()
    assert.equal(await card.locator('.source-entry').count(), 1)
    assert.doesNotMatch(await card.innerText(), /10:10|14:00|Устранили течь|гранулу подвезли|вероятная причина/i)
    const metrics = page.locator('.replay-overview .factors')
    await metrics.getByText(/^95,24\s*%$/).waitFor()
    await metrics.getByText(/^90\s*%$/).waitFor()
    assert.equal(await page.locator('.replay-overview .gauge-value').textContent(), '—')
    const pendingCounts = await page.locator('.replay-overview .output-totals dd').allTextContents()
    assert.deepEqual(pendingCounts.map(value => value.trim()), ['—', '—'])
    assert.equal(await page.locator('.replay-overview .output-composition i, .replay-overview .plan-balance').count(), 0)

    // Keep the incoming journal row and the selected detail visible in the same viewport.
    await page.setViewportSize({ width: 1440, height: 960 })
    await card.scrollIntoViewIfNeeded()
    const tick = await captureStopMotion(page, async () => {
      snapshot = { ...snapshot, as_of: snapshot.as_of.replace('09:45:', '09:46:'), downtime_seconds: 360 }
      await card.getByText('6 мин', { exact: true }).waitFor()
    })
    assert.deepEqual(tick, [], 'A clock tick should not replay any stop review animation')
    const evidence = await captureStopMotion(page, async () => {
      snapshot = final.snapshot
      events = final.events
      diagnostics = final.diagnostics.filter(event => !(event.type === 'analysis_result' && event.stop_id === 'S01-D2'))
        .map(event => event.type !== 'analysis_result' ? event : { ...event, suggestion: {
          ...event.suggestion, category: null, needs_clarification: true, explanation: 'Записи расходятся. Уточните причину.',
        } })
      await card.locator('.reason-summary.clarify').waitFor()
    })
    assert.deepEqual(evidence.sort(), ['reason', 'row', 'source'],
      'Receiving a second stop, a note and an AI result should reveal exactly the new review content')
    await feed.getByText('Нужно уточнение', { exact: true }).waitFor()
    await card.locator('.reason-summary.clarify').getByRole('heading', { name: 'Нужно уточнение' }).waitFor()
    assert.match(await card.locator('.reason-summary').innerText(), /\?/)
    const selected = await captureStopMotion(page, async () => {
      await journal.getByRole('button', { name: /^14:00/ }).press('Space')
      await card.getByRole('heading', { name: 'Идёт разбор причины' }).waitFor()
    })
    assert.ok(selected.includes('reason'), 'Selecting a different stop in the demonstration should reveal its reason')
    await card.locator('.sources').getByText('Нижний уровень в бункере', { exact: true }).waitFor()
    await metrics.getByText(/^88,89\s*%$/).waitFor()
    await metrics.getByText(/^90\s*%$/).waitFor()
    await page.locator('.replay-overview .gauge-value').filter({ hasText: /^76\s*%$/ }).waitFor()
    await metrics.getByText(/^95\s*%$/).waitFor()
    await page.locator('.plan-panel .metric-reading').filter({ hasText: /^91,2\s*%$/ }).waitFor()
    assert.equal(await page.getByRole('region', { name: 'Хронология смены' }).getByRole('button').count(), 2)
    const delayed = final.diagnostics.find(event => event.type === 'analysis_result' && event.stop_id === 'S01-D2')
    diagnostics = [...diagnostics, { ...delayed, text: 'QA_INTERNAL_ERROR', suggestion: {
      status: 'error', category: null, needs_clarification: false, explanation: 'QA_INTERNAL_ERROR',
    } }]
    pending = false
    await feed.getByText('Анализ недоступен', { exact: true }).waitFor()
    await card.locator('.reason-summary.error').waitFor()
    assert.equal(new URL(await card.getByRole('link').getAttribute('href'), origin).searchParams.get('stop'), 'S01-D2')
    assert.doesNotMatch(await page.locator('.telemetry').innerText(), /QA_INTERNAL_ERROR/)
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.reload()
    await journal.getByRole('button', { name: /^14:00/, pressed: true }).waitFor()
    const reduced = await captureStopMotion(page, async () => {
      await journal.getByRole('button', { name: /^09:40/ }).press('Space')
      await card.getByRole('heading', { name: 'Нужно уточнение' }).waitFor()
    })
    assert.deepEqual(reduced, [], 'Reduced motion must show the new selection immediately')
  } finally {
    releaseSummary()
    releaseHistory()
    await page.close()
  }
}

async function checkTechnicalDisclosure(page, model) {
  const toggle = page.getByRole('button', { name: 'Технические сведения', exact: true })
  const modelText = page.locator('.demo-provenance').getByText(model, { exact: true })
  await toggle.waitFor()
  const viewport = page.viewportSize()
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  for (const width of [1440, 320]) {
    await assertFits(page, width)
    await toggle.scrollIntoViewIfNeeded()
    await toggle.focus()
    for (const open of [true, false]) {
      const state = await toggle.evaluate(async button => {
        const panel = document.getElementById(button.getAttribute('aria-controls'))
        const before = panel.offsetHeight
        const top = button.getBoundingClientRect().top + scrollY
        button.click()
        await Promise.resolve()
        await Promise.resolve() // Let AutoAnimate observe the Vue insertion.
        const content = panel.querySelector('.disclosure-content')
        const entering = content?.getAnimations().some(animation =>
          animation.effect.getKeyframes().some(frame => Number(frame.opacity) === 0))
        const animations = panel.getAnimations()
        // Sample geometric motion halfway through, independently of CI frame rate.
        for (const animation of animations) {
          animation.pause()
          animation.currentTime = animation.effect.getComputedTiming().endTime / 2
        }
        const middle = panel.offsetHeight
        for (const animation of animations) animation.finish()
        return { before, middle, after: panel.offsetHeight, inert: panel.inert, entering,
          shift: button.getBoundingClientRect().top + scrollY - top,
          focused: button === document.activeElement }
      })
      const { before, middle, after } = state
      assert.ok(open ? before === 0 && middle > 0 && middle < after
        : after === 0 && middle > 0 && middle < before,
      'Technical details must animate height on ' + (open ? 'open' : 'close') + ' at ' + width + 'px')
      assert.equal(state.inert, !open)
      if (open) assert.ok(state.entering, 'AutoAnimate should reveal the technical details content')
      assert.equal(state.focused, true)
      assert.ok(Math.abs(state.shift) <= 1, 'Technical details toggle moved in the document')
      assert.equal(await toggle.getAttribute('aria-expanded'), String(open))
      await modelText.waitFor({ state: open ? 'visible' : 'hidden' })
    }
  }
  await page.setViewportSize(viewport)
  await page.emulateMedia({ reducedMotion: null })
}

async function watchReplay(page, origin, model) {
  const shiftFills = await checkStateKey(page, '.timeline', '.legend')
  const overviewAppearance = await reviewAppearance(page)
  await page.getByRole('link', { name: 'Демонстрация', exact: true }).click()
  await page.getByRole('heading', { name: 'Демонстрация S01' }).waitFor()
  await checkTechnicalDisclosure(page, model)
  const observer = await page.context().browser().newPage({ locale: 'ru-RU' })
  let runId
  try {
    await observer.goto(origin + '/?view=live')
    runId = await startFromTwoTabs(page, observer, origin)
    const [first, shared] = await Promise.all([page, observer].map(tab => nextCycleUpdate(tab, runId)))
    assert.ok(first.snapshot.produced > 0 && first.snapshot.produced < 1440)
    assert.equal(shared.snapshot.run_id, runId)
    await observer.locator('.feed-scroll').getByText(/^Цикл\s+\d/).first().waitFor()
    await checkLiveUpdatesStayStill(page)
    await page.reload()
    const resumed = await nextCycleUpdate(page, runId, first.next_after)
    assert.ok(resumed.snapshot.cycles > first.snapshot.cycles, 'The same run must advance across a reload')
    assert.equal(resumed.snapshot.run_id, runId)
    await page.locator('.feed-scroll').getByText(/^Цикл\s+\d/).first().waitFor()
    await page.waitForFunction(() => {
      const progress = Number(document.querySelector('[role="progressbar"]')?.getAttribute('aria-valuenow'))
      return progress > 0 && progress < 100
    })
    await checkLiveScrollAnchor(observer)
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
  assert.deepEqual(await checkStateKey(page, '.timeline', '.legend'), shiftFills)
  await page.getByText(/^1\s440\s*шт\.$/).first().waitFor()
  const feed = page.locator('.feed-scroll')
  const filters = page.getByRole('group', { name: 'Тип событий' })
  await filters.getByRole('button', { name: 'Состояния', exact: true }).click()
  for (const start of ['09:40:00', '14:00:00']) {
    await feed.getByRole('row').filter({ hasText: start }).filter({ hasText: 'Простой' }).waitFor()
  }
  await filters.getByRole('button', { name: 'Выпуск', exact: true }).click()
  await checkFinishedFeed(page)
  await checkStopFeed(page, origin, runId, overviewAppearance)
  await checkDelayedAnalysis(page.context().browser(), origin,
    await (await page.request.get(origin + '/api/runs/' + runId + '?after=0')).json())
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
    await checkOverviewAnalysis(browser, 'http://' + address)
    await checkShiftNavigation(browser, 'http://' + address)
    await checkShiftReport(browser, 'http://' + address)
    await checkReplayHistory(browser, 'http://' + address)
    const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, locale: 'ru-RU', reducedMotion: 'no-preference' })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    const model = await reviewShift(page, 'http://' + address)
    await watchReplay(page, 'http://' + address, model)
    await checkAmbiguousAndFailedSuggestions(page, 'http://' + address)
    assert.deepEqual(errors, [])
    console.log('Passed: automatic shift loading, operator review, saved decisions, mobile, stable KPI sizes, concurrent replay, scroll anchoring, shared stop review animations, reduced motion, progressive evidence, clarification and manual fallback.')
  } finally {
    await browser.close()
  }
}

main().catch(error => {
  console.error(error)
  process.exitCode = 1
})
