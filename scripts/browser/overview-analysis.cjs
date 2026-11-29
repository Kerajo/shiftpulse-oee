const assert = require('node:assert/strict')

async function checkOverviewAnalysis(browser, origin) {
  const page = await browser.newPage({ reducedMotion: 'reduce' })
  const path = '/api/shifts/TPA-02/S02'
  const results = new Map()
  const requests = []
  try {
    const summary = await (await page.request.get(origin + path)).json()
    const ids = summary.stops.map(stop => stop.record_id)
    assert.equal(ids.length, 2)
    await page.route('**' + path, route => route.fulfill({ json: {
      ...summary, stops: summary.stops.map(stop => ({
        ...stop, decision: null, suggested_category: results.get(stop.record_id)?.category ?? null,
        needs_clarification: false,
      })),
    } }))
    await page.route('**' + path + '/stops/**', async route => {
      const url = new URL(route.request().url())
      const [id, action] = url.pathname.slice((path + '/stops/').length).split('/')
      if (!action) {
        const detail = await (await route.fetch()).json()
        return route.fulfill({ json: { ...detail, decision: null, suggestion: results.get(id) ?? null } })
      }
      assert.equal(action, 'suggestion')
      assert.equal(url.searchParams.get('reuse'), 'true')
      requests.push(id)
      const result = { status: 'ok', category: 'other', needs_clarification: false, explanation: 'Тестовый разбор' }
      results.set(id, result)
      return route.fulfill({ json: result })
    })
    await page.goto(origin + '/?machine=TPA-02&shift=S02')
    const journal = page.locator('.stop-log')
    await journal.getByText('Вероятная причина', { exact: true }).nth(1).waitFor()
    assert.deepEqual(requests, ids)
    assert.equal(await journal.locator('.selected-row .stop-code').innerText(), ids[0])
    await page.reload()
    await journal.getByText('Вероятная причина', { exact: true }).nth(1).waitFor()
    assert.deepEqual(requests, ids)
  } finally {
    await page.close()
  }
}

async function checkShiftNavigation(browser, origin) {
  const page = await browser.newPage({ reducedMotion: 'reduce' })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  let finishAnalysis
  const waiting = new Promise(resolve => { finishAnalysis = resolve })
  try {
    await page.route('**/api/shifts/TPA-02/S02', async route => {
      const summary = await (await route.fetch()).json()
      for (const stop of summary.stops) Object.assign(stop, {
        decision: null, suggested_category: null, needs_clarification: false,
      })
      await route.fulfill({ json: summary })
    })
    await page.route('**/suggestion*', async route => {
      await waiting
      await route.fulfill({ json: { category: 'other', status: 'ok', needs_clarification: false, explanation: 'Тест' } })
    })
    const picker = page.getByRole('button', { name: /^Выбрать смену/ })
    async function choose(id) {
      await picker.click()
      await page.getByRole('group', { name: 'Смены' }).getByRole('button', { name: new RegExp(id) }).click()
    }
    const analyzing = page.waitForRequest(req => req.url().includes('S02-D0/suggestion'))
    await page.goto(origin + '/?machine=TPA-02&shift=S02')
    await analyzing
    await page.evaluate(() => { window.navigationTestDocument = true })
    await choose('S03')
    await page.locator('.stop-code').filter({ hasText: 'S03-D0' }).waitFor()
    finishAnalysis()
    await page.goBack()
    await page.getByText('S02-D0', { exact: true }).first().waitFor()
    await page.goForward()
    await page.getByText('S03-D0', { exact: true }).first().waitFor()
    await page.getByRole('link', { name: 'Демонстрация' }).click()
    await choose('S04')
    await page.getByRole('heading', { name: 'Демонстрация S04', exact: true }).waitFor()
    await page.waitForFunction(() => document.querySelector('.workspace-live .surface:not(.demo-loading)'))
    assert.equal(await page.evaluate(() => window.navigationTestDocument), true)
    assert.deepEqual(errors, [])
  } finally {
    finishAnalysis()
    await page.close()
  }
}

module.exports = { checkOverviewAnalysis, checkShiftNavigation }
