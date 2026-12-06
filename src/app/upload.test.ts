// Owner: U1. bun test src/app/upload.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { KNOWN, ak, coverage, matchProject, matchedRows, totals, zipNames } from './upload'

const paths = (id: keyof typeof KNOWN, root: string) => KNOWN[id].map((f) => [root, f.folder, f.name].filter(Boolean).join('/'))

test('ak normalises like the original', () => {
  expect(ak('Ö-plan DEL 1 (rev A).pdf')).toBe('oplandel1reva')
  expect(ak('E-BSK.pdf')).toBe('ebsk')
})

test('each project matches its own drop folder', () => {
  for (const id of Object.keys(KNOWN) as (keyof typeof KNOWN)[]) {
    if (!KNOWN[id].length) continue
    expect(matchProject(paths(id, 'Mapp'))).toBe(id)
  }
})

test('80 % threshold', () => {
  const all = paths('kolven', 'K')
  expect(coverage(all, KNOWN.kolven)).toBe(1)
  const n = Math.ceil(all.length * 0.8)
  expect(matchProject(all.slice(0, n))).toBe('kolven')
  expect(matchProject(all.slice(0, Math.floor(all.length * 0.7)))).toBe(null)
})

test('unknown folder does not match', () => {
  expect(matchProject(['Lärkan/AF.pdf', 'Lärkan/Rambeskrivning el.pdf', 'Lärkan/E-10-1-100.pdf'])).toBe(null)
})

test('Kolven folds the A-set into one row and counts pages', () => {
  const picked = paths('kolven', 'K').map((p) => ({ name: p.split('/').pop()!, path: p, size: 1 }))
  const rows = matchedRows('kolven', picked)
  const grp = rows.find((r) => r.icon === 'grp')!
  const nA = KNOWN.kolven.filter((f) => f.folder === 'A').length
  expect(grp.name).toBe(`A-ritningar · ${nA} filer`)
  expect(rows.reduce((a, r) => a + r.files, 0)).toBe(KNOWN.kolven.length)
  const t = totals('kolven', picked)
  expect(t.files).toBe(KNOWN.kolven.length)
  expect(t.pages).toBe(KNOWN.kolven.filter((f) => !/\.xlsx$/i.test(f.name)).reduce((a, f) => a + f.pages, 0))
})

test('zip central directory names', async () => {
  // Minimal stored zip with two entries, one in a folder (utf-8 flag set).
  const enc = new TextEncoder()
  const names = ['Mapp/Å.pdf', 'b.xlsx']
  const parts: number[] = [], cd: number[] = []
  const u16 = (a: number[], v: number) => a.push(v & 255, v >> 8 & 255)
  const u32 = (a: number[], v: number) => a.push(v & 255, v >> 8 & 255, v >> 16 & 255, v >>> 24 & 255)
  for (const n of names) {
    const nb = [...enc.encode(n)], off = parts.length, data = [1, 2, 3]
    u32(parts, 0x04034b50); u16(parts, 20); u16(parts, 0x800); u16(parts, 0); u16(parts, 0); u16(parts, 0); u32(parts, 0); u32(parts, 3); u32(parts, 3); u16(parts, nb.length); u16(parts, 0); parts.push(...nb, ...data)
    u32(cd, 0x02014b50); u16(cd, 20); u16(cd, 20); u16(cd, 0x800); u16(cd, 0); u16(cd, 0); u16(cd, 0); u32(cd, 0); u32(cd, 3); u32(cd, 3); u16(cd, nb.length); u16(cd, 0); u16(cd, 0); u16(cd, 0); u16(cd, 0); u32(cd, 0); u32(cd, off); cd.push(...nb)
  }
  const eocd: number[] = []
  u32(eocd, 0x06054b50); u16(eocd, 0); u16(eocd, 0); u16(eocd, names.length); u16(eocd, names.length); u32(eocd, cd.length); u32(eocd, parts.length); u16(eocd, 0)
  const blob = new Blob([new Uint8Array([...parts, ...cd, ...eocd])])
  const got = await zipNames(blob)
  expect(got.map((g) => g.path)).toEqual(names)
  expect(got[0].name).toBe('Å.pdf')
  expect(got[1].size).toBe(3)
})
