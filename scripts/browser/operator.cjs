const assert = require('node:assert/strict')
const { execFile } = require('node:child_process')
const { randomUUID } = require('node:crypto')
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
  const suggestion = await clickAndRead(page, card.getByRole('button', {
    name: /Предложить причину|Запросить снова/,
  }), shiftPath + '/stops/' + record + '/suggestion', 'POST')
  assert.equal(suggestion.category, category)
  await card.getByText(suggestion.explanation, { exact: true }).waitFor()
}

async function saveCategory(page, record, category) {
  const card = page.getByRole('region', { name: /^Остановка / })
  await card.getByRole('button', { name: /Исправить|Выбрать вручную/ }).click()
  await card.getByRole('combobox', { name: 'Причина остановки' }).selectOption(category)
  const [result, refreshed] = await Promise.all([
    clickAndRead(page, card.getByRole('button', { name: 'Сохранить' }),
      shiftPath + '/stops/' + record + '/decision', 'PUT'),
    page.waitForResponse(r => new URL(r.url()).pathname === shiftPath),
  ])
  assert.equal(result.decision, category)
  const summary = await refreshed.json()
  assert.equal(summary.stops.find(stop => stop.record_id === record).decision, category)
  await card.getByText('Решение сохранено.').waitFor()
}

async function assertFits(page, width) {
  await page.setViewportSize({ width, height: 900 })
  const actual = await page.evaluate(() => document.documentElement.scrollWidth)
  assert.ok(actual <= width, 'Viewport ' + width + 'px scrolls horizontally to ' + actual + 'px')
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
  await page.route(origin + importPath, route => route.fulfill({
    status: 503, json: { detail: 'Тестовый отказ импорта смены' },
  }), { times: 1 })
  await page.getByRole('button', { name: /Импортировать S01/ }).click()
  const alert = page.getByRole('alert')
  await alert.getByText('Тестовый отказ импорта смены').waitFor()
  assert.ok(await oee.isVisible(), 'The loaded shift must remain visible after an import error.')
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
  await requestReason(page, 'S01-D2', 'material', 'Нижний уровень в бункере',
    'Гранулу подвезли только к концу остановки.')
  await saveCategory(page, 'S01-D2', 'material')

  await page.getByRole('button', { name: /^09:40/ }).click()
  await requestReason(page, 'S01-D0', 'breakdown', 'Зафиксировано падение давления в контуре',
    'Устранили течь, после проверки запустились.')
  await saveCategory(page, 'S01-D0', 'breakdown')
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
  const card = page.getByRole('region', { name: /^Остановка 09:40/ })
  await card.getByText('Иное', { exact: true }).waitFor()
  await assertFits(page, 320)
  await page.getByRole('button', { name: /^Простой 14:00/ }).click()
  await page.getByRole('heading', { name: /^Остановка 14:00/ }).waitFor()
}

async function watchReplay(page) {
  await page.getByRole('link', { name: 'Эмулятор', exact: true }).click()
  await page.getByRole('heading', { name: 'Эмулятор смены S01' }).waitFor()
  const runId = 'browser-' + randomUUID()
  const path = '/api/runs/' + runId
  const watch = async () => {
    const update = await page.waitForResponse(async r => {
      if (new URL(r.url()).pathname !== path || r.status() !== 200) return false
      const { snapshot } = await r.json()
      return snapshot.cycles > 0 && !snapshot.finished
    }, { timeout: 75_000 })
    const { snapshot } = await update.json()
    assert.ok(snapshot.produced > 0 && snapshot.produced < 1440)
    const feed = page.getByRole('table')
    await feed.getByText(/^Цикл\s+\d/).first().waitFor()
    await page.getByText('Прогон завершён', { exact: true }).waitFor({ timeout: 75_000 })
    await page.getByText(/^1\s440\s*шт\.$/).first().waitFor()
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
    await page.getByRole('link', { name: 'Обзор смены', exact: true }).click()
    await page.getByRole('heading', { name: 'Обзор смены S01' }).waitFor()
    await page.goBack()
    await page.getByRole('heading', { name: 'Эмулятор смены S01' }).waitFor()
    await page.goForward()
    await page.getByRole('heading', { name: /^Остановка 14:00/ }).waitFor()
  }
  await Promise.all([
    watch(),
    compose('--profile', 'demo', 'run', '--rm', '--no-deps', 'replay',
      'python', '-m', 'oee.replay', '--speed', '1200', '--run-id', runId),
  ])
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
    await reviewShift(page, 'http://' + address)
    await watchReplay(page)
    assert.deepEqual(errors, [])
    console.log('Passed: import, both stop records, model suggestions, decisions, reload, mobile and live replay.')
  } finally {
    await browser.close()
  }
}

main().catch(error => {
  console.error(error)
  process.exitCode = 1
})
