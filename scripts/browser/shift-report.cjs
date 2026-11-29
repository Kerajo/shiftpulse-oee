const assert = require('node:assert/strict')

async function checkShiftReport(browser, origin) {
  const page = await browser.newPage({ locale: 'ru-RU', reducedMotion: 'reduce' })
  const unexpected = []
  const errors = []
  // Отчёт читает архив, а общая боковая панель загружает уведомления мастера.
  const allowedReads = new Set(['/api/reports/shifts', '/api/notifications'])
  page.on('pageerror', error => errors.push(error.message))
  function observeReportRequest(request) {
    const { pathname } = new URL(request.url())
    if (pathname.startsWith('/api/') && (request.method() !== 'GET' || !allowedReads.has(pathname))) {
      unexpected.push(request.method() + ' ' + pathname)
    }
  }
  try {
    page.on('request', observeReportRequest)
    await page.goto(origin + '/?view=report')
    await page.getByRole('heading', { name: 'Отчёт по сменам', exact: true }).waitFor()
    const primary = page.getByRole('region', { name: 'Основные показатели за период' })
    await primary.getByText('7 ч 11 мин', { exact: true }).waitFor()
    const shiftBars = primary.getByRole('figure').getByRole('link')
    assert.equal(await shiftBars.count(), 10)
    const peak = shiftBars.filter({ hasText: 'S05' })
    assert.equal(new URL(await peak.getAttribute('href'), origin).searchParams.get('shift'), 'S05')
    await primary.getByText('20', { exact: true }).waitFor()
    await primary.getByText(/^2,62\s*%$/).waitFor()
    const rejects = primary.getByRole('region', { name: 'Доля брака' })
    assert.equal(await rejects.getByRole('link').count(), 3)
    assert.equal(await page.getByRole('heading', { name: 'Эффективность оборудования' }).count(), 1)
    const production = page.getByRole('region', { name: 'Производственные показатели' })
    for (const title of ['Эффективность оборудования', 'Выполнение плана', 'Выпуск за период']) {
      await production.getByRole('heading', { name: title }).waitFor()
    }
    await page.getByRole('img', { name: /^OEE 79,54\s*%$/ }).waitFor()
    const formulas = page.getByRole('region', { name: 'Формулы и исходные данные' })
    const efficiency = production.getByRole('region', { name: 'Эффективность оборудования' })
    const formulasToggle = efficiency.getByRole('button', { name: 'Формулы и исходные данные' })
    assert.equal(await formulasToggle.getAttribute('aria-expanded'), 'false')
    assert.equal(await formulas.getByRole('heading', { level: 3 }).count(), 0)
    await formulasToggle.press('Enter')
    await formulas.waitFor()
    await formulas.getByRole('heading', { name: 'Без связи', exact: true }).waitFor()
    assert.equal(await formulas.getByRole('heading', { level: 3 }).count(), 8)
    const cardsBox = await production.boundingBox()
    const formulasBox = await formulas.boundingBox()
    assert.ok(Math.abs(cardsBox.width - formulasBox.width) < 2)
    await formulas.getByText(/373,6 мин/).waitFor()
    await formulasToggle.press('Space')
    assert.equal(await formulasToggle.getAttribute('aria-expanded'), 'false')
    await formulas.getByText(/373,6 мин/).waitFor({ state: 'hidden' })
    await page.getByText(/^94,79\s*%$/).first().waitFor()
    const causes = page.getByRole('region', { name: 'Простой по причинам' })
    assert.equal(await causes.getByRole('article').count(), 2)
    const nameSort = page.getByRole('columnheader').getByRole('button', { name: 'Смена', exact: true })
    const codes = page.getByRole('region', { name: 'Смены', exact: true }).locator('tbody a')
    assert.equal(await codes.first().innerText(), 'S01')
    assert.equal(await codes.last().innerText(), 'S10')
    await nameSort.click()
    assert.equal(await codes.first().innerText(), 'S10')
    const machine = page.getByRole('button', { name: /^Станок: / })
    await machine.click()
    await page.getByRole('group', { name: 'Станки', exact: true }).getByRole('button', { name: 'TPA-01' }).click()
    await page.getByRole('img', { name: /^OEE 78,44\s*%$/ }).waitFor()
    assert.equal(await shiftBars.count(), 5)
    assert.equal(await causes.getByRole('article').count(), 1)
    const reason = causes.locator('.reason-toggle').first()
    await reason.click()
    const stops = causes.locator('.stop-items:visible a')
    assert.ok(await stops.count())
    for (const url of await stops.evaluateAll(links => links.map(link => link.href))) {
      assert.ok(url.includes('TPA-01'))
    }
    const list = page.getByRole('region', { name: 'Смены', exact: true })
    const sorting = list.getByRole('button', { name: 'Простой', exact: true })
    await sorting.click()
    const link = list.getByRole('link', { name: 'Открыть смену S05', exact: true })
    await link.waitFor()
    assert.ok((await list.locator('tbody tr:visible').first().innerText()).includes('S05'),
      'The longest downtime should be first')
    assert.deepEqual(unexpected, [], 'The report should read its archive without importing shifts or starting diagnostics')
    page.off('request', observeReportRequest)

    const filteredUrl = page.url()
    // The overview may automatically request advice. This check only needs its archive data.
    await page.route('**/suggestion*', route => route.fulfill({ status: 503, json: { detail: 'Нет подсказки' } }))
    await link.press('Enter')
    await page.getByRole('heading', { name: 'Обзор смены S05' }).waitFor()
    await page.goBack()
    await link.waitFor()
    assert.equal(page.url(), filteredUrl)
    assert.equal(await machine.getAttribute('aria-label'), 'Станок: TPA-01')
    assert.ok((await list.locator('tbody tr:visible').first().innerText()).includes('S05'))
    await page.setViewportSize({ width: 320, height: 900 })
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    assert.deepEqual(errors, [])
  } finally {
    await page.close()
  }
}

module.exports = { checkShiftReport }
