// From a number to the page it comes from: the Källpanel, Underlag, Leveranskrav and Sök.
import { type Locator, type Page } from '@playwright/test'
import { drawn, expect, open, picture, READ, test } from './product'

/** The page's picture has the quoted words in the marked box, out to its right end. Another page's words end elsewhere. */
async function words(view: Locator) {
  await drawn(view)
  expect(await view.locator('[data-focus="true"]').first().evaluate((box: HTMLElement) => {
    const sheet = box.parentElement!, img = sheet.querySelector('img')!, scale = img.naturalWidth / sheet.clientWidth
    const c = new OffscreenCanvas(img.naturalWidth, img.naturalHeight).getContext('2d')!
    c.drawImage(img, 0, 0)
    const [x, y, w, h] = [box.offsetLeft + box.offsetWidth * 0.8, box.offsetTop, box.offsetWidth * 0.2, box.offsetHeight].map((n) => n * scale)
    return c.getImageData(x, y, w, h).data.some((shade) => shade < 128)
  }), 'the quoted words in the marked box').toBe(true)
}

/** The marked box is in sight and lies on the quoted line: how far down the page the line starts, in percent. */
async function marked(page: Page, sheet: string, line: number) {
  const panel = page.getByTestId('kallpanel')
  await expect.poll(async () => {
    const s = await panel.getByLabel(sheet).boundingBox()
    const f = await panel.getByTestId('source-page').locator('[data-focus="true"]').first().boundingBox()
    return s && f && Math.abs((f.y - s.y) / s.height * 100 - line) < 1
  }, sheet).toBe(true)
  await expect(panel.getByTestId('source-page').locator('[data-focus="true"]').first()).toBeInViewport({ ratio: 1 })
  await words(panel.getByTestId('source-page'))
}

test('a post\'s source is the page it is quoted from with the words marked, in a text, in a list and on a scan', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 })   // a small laptop
  const note = page.getByTestId('source-note')
  await open(page, `${READ}/moment?sel=p:1.1`)
  await marked(page, 'Beskrivning, sida 1', 14.3)
  await expect(note).toHaveCount(0)
  await page.goto(`${READ}/moment?sel=p:1.3`)
  await marked(page, 'Beskrivning, sida 2', 14.3)
  await page.goto(`${READ}/moment?sel=p:1.2`)
  await marked(page, 'Elmängder, sida 1', 10)
  await picture(page, 'source-list')
  await page.goto(`${READ}/moment?sel=p:2.2`)
  await marked(page, 'Utebelysning, sida 1', 23.5)
  await expect(note).toHaveText('Skannad, svårläst · tolkad ur bilden')
  await picture(page, 'source-scan')
  // a section shows the lines of its posts on the page, each tagged with its number
  await page.goto(`${READ}/moment?sel=s:1`)
  await expect(page.getByTestId('source-page').locator('[data-focus="true"]')).toHaveText('1.1')
})

test('the drawing opens with a ring around each lamp counted, and leads back to the post', async ({ page }) => {
  await open(page, `${READ}/moment?sel=p:2.1`)
  await page.getByTestId('drawn-2.1').getByRole('button', { name: 'E-10 · 4 st' }).click()
  await expect(page).toHaveURL(/\/underlag\?doc=D3&page=1/)
  await expect(page.getByTestId('ul-view').locator('[data-focus="true"]')).toHaveCount(4)
  await drawn(page.getByTestId('ul-view'))
  await picture(page, 'drawing')
  await page.getByRole('button', { name: /^Tillbaka till Kalkyl/ }).click()
  await expect(page.getByTestId('kallpanel')).toContainText('Post 2.1')
  await page.getByTestId('ptab-mangder').click()
  await expect(page.getByTestId('ma-drawn-2.1')).toContainText(/Armatur A1 i trapphuset\s*3\s*4/)
  await expect(page.getByRole('button', { name: /^Kabel i garage 240 Angivet/ })).toBeVisible()
  await picture(page, 'mangder')
})

test('Underlag lists what each document gave, the file that was not read and what is missing, and opens a file', async ({ page }) => {
  await open(page, `${READ}/underlag`)
  await expect(page.getByTestId('ul-doc-D1')).toContainText('4 poster')
  await expect(page.getByTestId('ul-doc-D2')).toContainText('Lista')
  await expect(page.getByTestId('ul-doc-D5')).toContainText('1 sida skannad, svårläst')
  await expect(page.getByTestId('ul-unread-file')).toContainText('E-20 Plan 2.dwg')
  await expect(page.getByTestId('ul-unread-file')).toContainText('Kunde inte läsas')
  await expect(page.getByTestId('flag-F1')).toContainText('Ritning över undercentralen saknas')
  await picture(page, 'underlag')
  await page.getByTestId('ul-doc-D1').click()
  await page.getByLabel('Nästa sida').click()
  await expect(page.getByTestId('ul-view')).toContainText('Sida 2 av 2')
  await page.goBack()
  await expect(page.getByTestId('ul-doc-D1')).toBeVisible()
})

test('Leveranskrav says which posts hold a requirement and why another has none, and its page link leads there and back', async ({ page }) => {
  await open(page, `${READ}/krav`)
  await page.getByTestId('krav-flt-all').click()
  await expect(page.getByTestId(/^krav-K\d+$/)).toHaveCount(10)
  const own = page.getByTestId('krav-K6'), aside = page.getByTestId('krav-K4')
  await expect(own).toContainText('1.3 Dosor för laddplatser')
  await expect(aside).toContainText('Ingen egen post')
  await expect(aside).not.toContainText('Kan påverka priset')
  await aside.click()
  await expect(page.getByTestId('kallpanel')).toContainText('Byggentreprenören ordnar byggströmmen.')
  await picture(page, 'krav')
  // the Källpanel stays closed until something is picked, such as a post that holds a requirement
  await page.getByRole('button', { name: 'Dölj källpanelen' }).click()
  await expect(page.getByTestId('kallpanel')).toHaveCount(0)
  await own.getByRole('button', { name: '1.3 Dosor för laddplatser' }).click()
  await expect(page.getByTestId('kallpanel')).toContainText('Post 1.3')
  await own.getByRole('button', { name: 'Beskr s. 2' }).click()
  await expect(page).toHaveURL(/\/underlag\?doc=D1&page=2/)
  await expect(page.getByTestId('ul-view').locator('[data-focus="true"]')).toBeInViewport()
  await words(page.getByTestId('ul-view'))
  await page.getByRole('button', { name: /^Tillbaka till Leveranskrav/ }).click()
  await expect(page.getByTestId('krav-flt-all')).toHaveAttribute('aria-pressed', 'true')
})

test('Sök finds a word in the posts, the documents and the questions, and each hit opens where it is', async ({ page }) => {
  await open(page, `${READ}/moment`)
  await expect(page.getByTestId('search-btn')).toBeVisible()
  await page.keyboard.press('Control+k')
  const found = page.getByTestId('search-results'), input = page.getByTestId('search-input')
  await input.fill('zzqx')
  await expect(page.getByTestId('search-summary')).toHaveText('Inga träffar. Prova ett annat ord.')
  await input.fill('uttag')
  await expect(page.getByTestId('search-summary')).toContainText('"uttag" finns på 2 sidor i underlaget.')
  await expect(found.getByText('Uttag i källaren', { exact: true })).toBeVisible()
  await picture(page, 'search')
  await found.getByText('Antalet uttag skiljer sig').click()
  await expect(page).toHaveURL(/\/fragor\?sel=f/)
  await expect(page.getByTestId('fr-f:F2')).toHaveAttribute('aria-current', 'true')
  await expect(page.getByTestId('kallpanel')).toContainText('mängdförteckningen 14')
  await picture(page, 'questions')
  await page.getByTestId('search-btn').click()
  await found.getByText('Montera 12 uttag i källaren.').click()
  await expect(page).toHaveURL(/\/underlag\?doc=D1&page=1/)
  await expect(page.getByTestId('ul-view').locator('[data-focus="true"]')).toBeInViewport()
})
