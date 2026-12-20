// Invented status replies only. A lost POST reply may mean the server already acted.
import { expect, test, type Page } from '@playwright/test'

async function reading(page: Page) {
  const project = { id: 'prov', name: 'Prov', run_id: 'r1', addedAt: new Date().toISOString(), removable: true }
  const start = { at: project.addedAt, step: 'run', event: 'start' }
  const active = [start, { ...start, step: 'frame' }]
  const end = { ...start, event: 'end', outcome: 'cancelled' }
  const state = { offline: false, running: true, attempt: 'a', posts: [] as string[], answer: 503, loseStatus: false, starting: false, oldReplies: 0 }
  await page.route('**/api/projects', (route) => state.offline ? route.abort() : route.fulfill({
    json: [{ ...project, reading: { running: state.running, end: state.running ? null : end } }],
  }))
  await page.route('**/api/projects/prov/runs/r1**', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (request.method() === 'POST') {
      expect(request.headers()['x-reading-attempt']).toBe(state.attempt)
      const action = url.pathname.split('/').pop()!
      state.posts.push(action)
      if (state.answer) return route.fulfill({ status: state.answer, json: {} })
      state.offline = state.loseStatus
      if (action === 'retry') state.starting = true
      else state.running = false
      return route.abort()
    }
    if (state.offline) return route.abort()
    if (state.starting) state.oldReplies++
    const { running, attempt } = state
    const events = attempt === 'b' ? [...active, end, ...active] : running ? active : [...active, end]
    const version = url.searchParams.get('preview')
    const preview = !running || !version ? undefined : version === attempt ? version : {
      slug: 'prov', run_id: 'r1', attempt, version: attempt, processed: 1, total: 3,
      docs: [{ id: 'D1', name: 'Elbeskrivning', printed: false }],
      rows: [{ text: `Krav ${attempt}`, refs: [{
        d: 'D1', name: 'Elbeskrivning.pdf', p: 1, line: 1, endLine: 1, q: 'Montera uttag.', ar: 1.5, ocr: false, boxes: [[1, 2, 3, 4]],
      }] }],
    }
    return route.fulfill({
      headers: { 'X-Reading-Attempt': attempt },
      json: { run_id: 'r1', running, files: null, events, now: new Date().toISOString(), preview },
    })
  })
  await page.goto('/p/prov/oversikt')
  await expect(page.getByTestId('requirements-preview')).toContainText('Krav a')
  return state
}

test('loss of status retires the preview and live clock, and a reload recovers without a second upload', async ({ page }) => {
  const state = await reading(page)
  const clock = page.getByTestId('reading-elapsed')
  const list = page.getByTestId('requirements-preview')
  await expect(clock).toBeVisible()
  state.offline = true
  await expect(page.getByTestId('reading-note')).toContainText('Det går inte att nå Estim')
  await expect(page.getByText('Senast kända läge')).toBeVisible()
  await expect(page.getByTestId('reading-cancel')).toBeDisabled()
  await expect(page.getByTestId('reading').locator('.spin')).toHaveCount(0)
  await expect(clock).toHaveCount(0)
  await expect(list).toHaveCount(0)
  state.offline = false
  await expect(list).toContainText('Krav a')
  await expect(clock).toBeVisible()
  state.offline = true
  await page.reload()
  await expect(page.getByTestId('projects-reconnecting')).toContainText('Vi försöker igen automatiskt')
  await expect(list).toHaveCount(0)
  state.offline = false
  await expect(list).toContainText('Krav a')
  await expect(page.getByTestId('projects-reconnecting')).toHaveCount(0)
  expect(state.posts).toEqual([])
})

test('failed actions are explained and a lost answer is checked without repeating the action', async ({ page }) => {
  const state = await reading(page)
  const cancel = page.getByTestId('reading-cancel')
  const retry = page.getByTestId('reading-retry')
  const note = page.getByTestId('reading-note')
  await cancel.click()
  await expect(note).toContainText('Försök att avbryta igen')
  await expect(cancel).toBeEnabled()
  state.answer = 0
  state.loseStatus = true
  await cancel.click()
  await expect(note).toContainText('Vi vet ännu inte om läsningen avbröts')
  await expect(cancel).toBeDisabled()
  await expect(page.getByTestId('requirements-preview')).toHaveCount(0)
  state.offline = false
  await expect(page.getByTestId('reading-now')).toHaveText('Läsningen är avbruten')
  state.answer = 409
  await retry.click()
  await expect(note).toContainText('Läsningen har inte startat igen')
  state.answer = 0
  state.loseStatus = false
  await retry.click()
  // The old attempt remains stopped for several polls while the next reader starts.
  await expect.poll(() => state.oldReplies).toBeGreaterThanOrEqual(3)
  await expect(retry).toBeDisabled()
  state.starting = false
  state.running = true
  state.attempt = 'b'
  await expect(page.getByTestId('requirements-preview')).toContainText('Krav b')
  await expect(page.getByTestId('requirements-preview')).not.toContainText('Krav a')
  await expect(cancel).toBeEnabled()
  expect(state.posts).toEqual(['cancel', 'cancel', 'retry', 'retry'])
})
