import { expect, test } from '@playwright/test'
import type { ProjectBundle } from '../src/types/bundle'
import type { QualityReview } from '../src/types/quality'

// Extend the invented runs for this browser only. The other specs exercise their original readings.
const review: QualityReview = { unresolved: {}, missingMaterials: {}, unresolvedTallies: 0, undocumentedAssumptions: 0, assumedPurchases: 0 }

test('a calculation opens the chosen quantity row and the drawing it cites', async ({ page }) => {
  await page.route('**/api/projects/kv-lyktan', async (route) => {
    const response = await route.fetch()
    const b: ProjectBundle = await response.json()
    const part = { role: 'add' as const, action: 'Montera', item: 'armatur', spec: 'A1', unit: 'st' }
    const parts = [
      { ...part, index: 1, row: 'n3', location: 'Plan 1', what: 'A1 på plan 1', n: 4 },
      { ...part, index: 2, row: 'n7', location: 'Plan 2', what: 'A1 på plan 2', n: 3 },
    ]
    // The existing first row belongs to another post. Neither the observation index nor the array position is a row ID.
    const refs = b.posts.find((p) => p.nr === '1.1')!.qtyRefs!
    const rows = b.tables.find((t) => t.id === 'counts')!.rows
    parts.forEach(({ row, what, n }, i) => rows.push({ id: row, cells: { what, n }, posts: ['1.1'], refs: [refs[i]] }))
    b.qualityReview = { ...review, calculations: {
      '1.1': { status: 'open', code: 'delta', reason: 'Postens mängd avviker.', proposed: 8, unit: 'st', total: 7, delta: 1, parts },
    } }
    await route.fulfill({ response, json: b })
  })

  const panel = page.getByRole('complementary', { name: 'Källa i underlaget' })
  for (const [plan, quote] of [[1, 'A1'], [2, 'A1 A1']] as const) {
    await page.goto('/p/kv-lyktan/moment?sel=p:1.1')
    await expect(panel.getByText('Summa 4 + 3 = 7 st')).toBeVisible()
    await panel.getByRole('button', { name: `E-10 s. ${plan} →` }).click()
    await expect(panel.getByRole('heading', { name: `A1 på plan ${plan}` })).toBeVisible()
    await expect(panel.getByText(`Sida ${plan} av 3`)).toBeVisible()
    await expect(panel.getByText(`”${quote}”`, { exact: true })).toBeVisible()
  }
})

test('links between a material requirement and its purchase work both ways when two products share a post', async ({ page }) => {
  await page.route('**/api/projects/brf-lonnen', async (route) => {
    const response = await route.fetch()
    const b: ProjectBundle = await response.json()
    b.qualityReview = review
    b.krav.find((k) => k.id === 'K1')!.cat = 'material'
    b.products.find((p) => p.id === 'P1')!.materialIds = ['K1']
    b.krav.push({
      id: 'K7', cat: 'material', status: 'kalkyl', text: 'Centralen ska ha jordfelsbrytare.', posts: ['1.1'],
      refs: [{ d: 'D1', p: 1, q: 'Entreprenören ansvarar för att befintlig central kompletteras med jordfelsbrytare typ B.' }],
    })
    b.products.find((p) => p.id === 'P3')!.materialIds = ['K7']
    await route.fulfill({ response, json: b })
  })

  await page.goto('/p/brf-lonnen/krav?sel=k:K7')
  const panel = page.getByRole('complementary', { name: 'Källa i underlaget' })
  const purchase = panel.getByRole('button', { name: 'Jordfelsbrytare typ B →' })
  await expect(purchase).toContainText('6 st · Mängd antagen')
  await expect(purchase).toContainText('Post 1.1 · Beskr. s. 1')
  await expect(panel.getByRole('button', { name: /Laddbox Volta .* →/ })).toHaveCount(0)
  await purchase.click()
  await expect(panel.getByRole('heading', { name: 'Jordfelsbrytare typ B' })).toBeVisible()
  await expect(panel.getByText('”kompletteras med jordfelsbrytare typ B”')).toBeVisible()

  await expect(panel.getByRole('button', { name: 'Sex laddboxar monteras på vägg. →' })).toHaveCount(0)
  await panel.getByRole('button', { name: 'Centralen ska ha jordfelsbrytare. →' }).click()
  await expect(panel.getByRole('heading', { name: 'Centralen ska ha jordfelsbrytare.' })).toBeVisible()
  await expect(panel.getByText('”Entreprenören ansvarar för att befintlig central kompletteras med jordfelsbrytare typ B.”')).toBeVisible()
})
