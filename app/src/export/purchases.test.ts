// bun test src/export/purchases.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { purchaseCsv } from './purchases'

test('the purchase list is written as the private server writes it (api/review.py, purchases)', async () => {
  const csv = purchaseCsv([
    { name: 'Kabel', q: 12.5, unit: 'm', enr: '24 803 65', lvl: 'B' },
    { name: 'Uttag; dubbelt', q: null, unit: 'st', lvl: 'A' },
    { name: 'Dosa', q: 3, unit: 'st', lvl: 'B' },
    { name: 'Rör', q: 40, unit: 'm', lvl: 'SM' },
  ])
  const bytes = new Uint8Array(await csv.arrayBuffer())
  expect([...bytes.slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf])
  expect(new TextDecoder('utf-8', { ignoreBOM: true }).decode(bytes.slice(3)).split('\r\n')).toEqual([
    'Artikel;Mängd;Enhet;E-nummer', 'Kabel;12,5;m;24 803 65', '"Uttag; dubbelt";;st;', 'Dosa;3;st;', 'Rör;;m;', ''])
})

test('tender text that looks like a formula is written as text, as the server writes it', async () => {
  const csv = purchaseCsv([
    { name: '=1+1', q: 2, unit: '@st', enr: '+46', lvl: 'B' },
    { name: '-Kabel', q: 1, unit: 'm', enr: '\t24', lvl: 'B' },
  ])
  expect((await csv.text()).replace('\ufeff', '').split('\r\n').slice(1)).toEqual(["'=1+1;2;'@st;'+46", "'-Kabel;1;m;'\t24", ''])
})
