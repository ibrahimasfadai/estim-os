// The tender form on Anbud. The run in runs/kv-linden is invented: an AF page and a form page. The reading listed eight
// fields: one the form does not print, whose quote the check dropped, and a price it answered, which is never filled.
import { test, expect } from '@playwright/test'

const P = '/p/kv-linden'
type Src = { d: string; p: number; q: string }
type Field = { id: string; label: string; kind: string; value?: string; src: Src; valueSrc?: Src }

test('each field of the form is filled with its source or marked as the estimator\'s to fill', async ({ page }) => {
  const b = (await (await page.request.get('/api/projects/kv-linden')).json()) as { docs: { id: string; name: string }[]; anbud: { sections: { fields: Field[] }[] } }
  const fields = b.anbud.sections.flatMap((s) => s.fields)
  expect(fields.map((f) => [f.label, f.kind])).toEqual([
    ['Företagets namn', 'text'], ['Organisationsnummer', 'text'], ['Anbudssumma', 'price'], ['Timpris elektriker', 'price'],
    ['Anbudet gäller till och med', 'readonly'], ['Garantitid', 'readonly'], ['Namnteckning', 'text']])
  await page.goto(`${P}/anbud`)
  await expect(page.getByTestId('anbud-doc')).toBeVisible()
  await expect(page.locator('[data-testid^="anbud-row-"]')).toHaveCount(fields.length)
  const panel = page.getByTestId('kallpanel')
  // the source shown is its page, named, with the quote boxed on it
  const opened = async (s: Src, what: string) => {
    await expect(panel.getByLabel(`${b.docs.find((d) => d.id === s.d)!.name}, sida ${s.p}`), what).toBeVisible()
    await expect(panel.getByTestId('source-page').locator('[data-focus="true"]').first(), what).toBeVisible()
  }
  for (const f of fields) {
    const row = page.getByTestId(`anbud-row-${f.id}`)
    await expect(row).toContainText(f.label)
    const chips = row.getByRole('button', { name: /s\. \d/ })
    if (f.kind === 'readonly') {
      await expect(row.getByTestId(`anbud-who-${f.id}`)).toHaveText('Ifyllt ur underlaget')
      await expect(row.getByTestId(`anbud-field-${f.id}`)).toContainText(f.value!)
      await expect(chips, f.label).toHaveCount(2)
      await chips.nth(1).click()
      await opened(f.valueSrc!, `${f.label}: the value's source`)
    } else {
      await expect(row.getByTestId(`anbud-who-${f.id}`)).toHaveText('Du fyller i')
      await expect(row.getByRole('textbox', { name: f.label })).toHaveValue('')
      await expect(chips, f.label).toHaveCount(1)
    }
    await chips.first().click()
    await opened(f.src, `${f.label}: where the form prints it`)
    await expect(page.getByTestId('kallpanel')).toContainText(f.label)
  }
  await expect(page.getByTestId('anbud-doc').getByText('Befattning')).toHaveCount(0)
  // the form's page claims nothing the form does not print: no date of today, no project facts as its head
  const doc = await page.getByTestId('anbud-doc').innerText()
  for (const s of ['Sista anbudsdag', 'Entreprenad', 'Till']) expect(doc, s).not.toContain(s)
})
