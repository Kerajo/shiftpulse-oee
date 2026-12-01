const assert = require('node:assert/strict')

// Only the replay endpoints are simulated. Archive data and the application are read from the test stack.
async function checkReplayHistory(browser, origin) {
  const page = await browser.newPage({ locale: 'ru-RU', reducedMotion: 'reduce' })
  const second = { machine_id: 'TPA-02', shift_id: 'S02' }
  const third = { machine_id: 'TPA-01', shift_id: 'S03' }
  const options = [{ machine_id: 'TPA-01', shift_id: 'S01' }, second, third, { machine_id: 'TPA-02', shift_id: 'S04' }]
  const summary = async ({ machine_id, shift_id }) => {
    const response = await page.request.get(origin + '/api/shifts/' + machine_id + '/' + shift_id)
    assert.equal(response.status(), 200)
    return response.json()
  }
  try {
    const [s2, s3] = await Promise.all([summary(second), summary(third)])
    const saved = {
      ...second, run_id: 'history-test-02', web_managed: true, finished: true, state: 'RUN',
      occurred_at: s2.end, as_of: s2.end, cycles: s2.produced / s2.active_cavities,
      produced: s2.produced, downtime_seconds: s2.downtime_seconds,
    }
    const running = {
      ...third, run_id: 'history-test-03', web_managed: true, speed_multiplier: 1, finished: false, state: 'RUN',
      occurred_at: s3.start, as_of: s3.start, cycles: 0, produced: 0, downtime_seconds: 0,
    }
    const events = [
      ...s2.intervals.map((i, n) => ({
        type: 'state_changed', seq: n + 1, occurred_at: i.start, state: i.state, record_id: i.record_id,
      })),
      { type: 'shift_finished', seq: s2.intervals.length + 1, occurred_at: s2.end },
    ]
    const stop = s2.stops.at(-1)
    const note = { id: 'test-note', stop_id: stop.record_id, type: 'master_note', occurred_at: stop.end, text: 'Заметка из завершённого прогона S02' }
    let latest = saved
    let starts = 0
    await page.route('**/api/**', async route => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.pathname === '/api/runs/start' && request.method() === 'POST') {
        assert.deepEqual(request.postDataJSON(), { ...third, speed_multiplier: 1 })
        latest = running
        starts++
        return route.fulfill({ json: running })
      }
      if (url.pathname === '/api/runs/' + running.run_id + '/speed' && request.method() === 'PUT') {
        assert.deepEqual(request.postDataJSON(), { speed_multiplier: 2 })
        running.speed_multiplier = 2
        return route.fulfill({ json: { speed_multiplier: 2 } })
      }
      if (request.method() !== 'GET') return route.fulfill({ status: 405 })
      if (url.pathname === '/api/runs/options') return route.fulfill({ json: options })
      if (url.pathname === '/api/runs/latest') {
        const match = [latest, saved].find(run => run.machine_id === url.searchParams.get('machine_id') && run.shift_id === url.searchParams.get('shift_id'))
        const result = url.searchParams.has('shift_id') ? match ?? null : latest
        return route.fulfill({ contentType: 'application/json', body: JSON.stringify(result) })
      }
      if (url.pathname.startsWith('/api/runs/')) {
        const isArchive = url.pathname === '/api/runs/' + saved.run_id
        assert.ok(isArchive || url.pathname === '/api/runs/' + running.run_id)
        const history = isArchive ? events : [{ type: 'state_changed', seq: 1, occurred_at: s3.start, state: 'RUN' }]
        return route.fulfill({ json: {
          snapshot: isArchive ? saved : running, next_after: history.length,
          events: history.filter(event => event.seq > Number(url.searchParams.get('after'))),
          diagnostics: isArchive ? [note] : [], diagnostics_pending: false,
        } })
      }
      return route.continue()
    })
    async function choose(shiftId) {
      await page.getByRole('button', { name: /^Выбрать смену, текущая/ }).click()
      await page.getByRole('group', { name: 'Смены', exact: true }).getByRole('button', { name: new RegExp(shiftId) }).click()
      await page.getByRole('heading', { name: 'Ход смены ' + shiftId }).waitFor()
    }
    const speed = page.getByRole('button', { name: 'Двойная скорость' })
    async function checkSecond() {
      await page.getByText('Прогон завершён', { exact: true }).waitFor()
      assert.equal(await speed.count(), 0)
      await page.getByRole('region', { name: 'Прокрутка ленты событий' }).getByText(note.text).waitFor()
      await page.locator('#live-report-action').getByRole('button', { name: 'Скачать отчёт', exact: true }).waitFor()
      const cycles = page.locator('.run-metrics div').filter({ has: page.getByText('Циклы', { exact: true }) }).locator('dd')
      assert.equal(Number((await cycles.innerText()).replace(/\s/g, '')), saved.cycles)
    }
    await page.goto(origin + '/?view=live')
    await checkSecond()
    await choose('S03')
    await page.getByText('До запуска', { exact: true }).waitFor()
    assert.equal(await speed.count(), 0)
    await page.getByRole('button', { name: 'Запустить S03', exact: true }).click()
    await page.getByRole('button', { name: 'Эмулятор работает', exact: true }).waitFor()
    assert.equal(await speed.getAttribute('aria-pressed'), 'false')
    await speed.click()
    await page.getByRole('button', { name: 'Двойная скорость', pressed: true }).waitFor()
    await choose('S02')
    await checkSecond()
    assert.ok(await page.locator('.run-action').isEnabled())
    const nav = page.getByRole('navigation', { name: 'Основная навигация' })
    await nav.getByRole('link', { name: 'Обзор смены' }).click()
    await page.locator('.reasons').waitFor()
    await nav.getByRole('link', { name: 'Демонстрация' }).click()
    await checkSecond()
    await page.goBack()
    await page.locator('.reasons').waitFor()
    await page.goForward()
    await checkSecond()
    await nav.getByRole('link', { name: 'Отчёт по сменам' }).click()
    await page.getByRole('region', { name: 'Основные показатели за период' }).waitFor()
    await page.goBack()
    await checkSecond()
    await page.reload()
    await checkSecond()
    assert.ok(await page.locator('.run-action').isEnabled())
    await choose('S04')
    await page.getByText('До запуска', { exact: true }).waitFor()
    assert.equal(await page.getByRole('button', { name: 'Скачать отчёт' }).count(), 0)
    assert.ok(await page.locator('.run-action').isEnabled())
    assert.equal(starts, 1)
  } finally {
    await page.close()
  }
}

module.exports = { checkReplayHistory }
