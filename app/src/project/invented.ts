/** An invented project for the tests that draw a whole one: files of each kind, a post of each level, two shares, the
 * questions and notes Frågor och risker lists, and a tender form with a sum in it. */
import type { Doc, Post, ProjectBundle, Rect, Ref } from '../types/bundle'
import type { Cited, Review, ReviewPost } from '../types/review'

const doc = (id: string, name: string, short: string, group: string, pages: number, o: Partial<Doc> = {}): Doc => ({
  id, name, short, group, type: '', file: `${name}.pdf`, kind: 'pdf', view: 'page', relevant: true,
  pages: Array.from({ length: pages }, () => ({ status: 'read', summary: '' })), ...o,
})
const post = (nr: string, name: string, q: number | null, unit: string, t: number, o: Partial<Post>): Post =>
  ({ nr, sec: nr.split('.')[0], name, q, unit, t, lvl: 'B', refs: [], ...o })
const el = (p: number, q: string): Ref => ({ d: 'el', p, q })
const OBJ: Ref = { d: 'obj', p: 1, q: 'Hus 1' }

export const invented: ProjectBundle = {
  meta: {
    id: 'kv-tallen', name: 'Kv. Tallen', client: 'Bostads AB Tallen', kind: 'Stambyte', deadline: '2026-03-02', contract: 'Totalentreprenad',
    role: 'Underentreprenör', status: 'Under kalkyl', kpi: { label: 'lägenheter', count: 82 }, addedAt: '2026-01-05T09:00:00',
  },
  docs: [
    doc('el', 'Beskrivning el', 'El', 'EL', 33),
    doc('af', 'Administrativa föreskrifter', 'AF', 'AF', 28),
    doc('e301', 'Belysningsplan trapphus', 'E-3-01', 'EL', 1, { sheet: { code: 'E-3-01', title: 'Plan 3' } }),
    doc('kut', 'Kulvertritning', 'Kulvert', 'Övriga', 1),
    doc('flytt', 'Flyttinformation', 'Flytt', 'Övriga', 2),
    doc('obj', 'Objektslista', 'Objekt', 'Övriga', 1, { kind: 'xlsx', file: 'Objektslista.xlsx' }),
    doc('lgh', 'Lägenhetsförteckning', 'Lägenhetsförteckning', 'Övriga', 1, { kind: 'xlsx', file: 'Lägenhetsförteckning.xlsx' }),
  ],
  files: [
    { name: 'Beskrivning el.pdf', pages: 33, doc: 'el' }, { name: 'Administrativa föreskrifter.pdf', pages: 28, doc: 'af' },
    { name: 'Belysningsplan trapphus.pdf', pages: 1, doc: 'e301' }, { name: 'Kulvertritning.pdf', pages: 1, doc: 'kut' },
    { name: 'Flyttinformation.pdf', pages: 2, doc: 'flytt' }, { name: 'Objektslista.xlsx', pages: 1, doc: 'obj' },
    { name: 'Lägenhetsförteckning.xlsx', pages: 1, doc: 'lgh' },
  ],
  sections: [{ k: '1', name: 'Lägenheter' }, { k: '2', name: 'Badrum' }, { k: '5', name: 'Kulvert' }, { k: '6', name: 'Trapphus' }, { k: '7', name: 'Hissar' }, { k: '10', name: 'Arbetsledning' }],
  posts: [
    post('1.1', 'Mätarskåp i trapphus', 6, 'st', 4, { refs: [el(20, 'Mätarskåp byts i samtliga trapphus'), OBJ] }),
    post('1.2', 'Provning och driftsättning', 82, 'lgh', 6, { lvl: 'A', basis: 'Bedömt: sex timmar per lägenhet.', refs: [el(31, 'Varje lägenhet provas'), OBJ] }),
    post('1.3', 'Ny lägenhetscentral', 82, 'st', 9.56, { refs: [el(24, '82 st lägenhetscentraler')] }),
    post('2.1', 'Uttag i badrum', 90, 'st', 0.8, { lvl: 'R', refs: [el(9, 'Badrum förses med ett uttag'), OBJ], qtyRefs: [{ d: 'lgh', p: 1, q: 'Badrum' }] }),
    post('2.2', 'Golvvärme i badrum', 90, 'st', 1.5, { lvl: 'R', refs: [el(10, 'Golvvärme i badrum'), OBJ], qtyRefs: [{ d: 'lgh', p: 1, q: 'Badrum' }] }),
    post('2.6', 'Rivning av äldre ledningar', 90, 'rum', 0.5, { lvl: 'A', basis: 'Ingår vid stambyte.' }),
    post('2.8', 'Efterlagning', null, '%', 0.05, { pctOf: { secs: ['2'], label: 'moment 2' }, refs: [el(9, 'Efterlagning ingår')] }),
    post('5.1', 'Kabelstege i kulvert', 120, 'm', 0.4, { refs: [{ d: 'kut', p: 1, q: 'Kabelstege 120 m' }, OBJ] }),
    post('6.1', 'Armatur vid entré', 35, 'st', 0.7, { lvl: 'A', basis: 'Antaget: en armatur per trapphusplan', refs: [el(12, 'Entréer förses med armatur'), OBJ] }),
    post('6.3', 'Armatur i trapphus', 60, 'st', 0.7, { lvl: 'A', estimate: { q: 60, lo: 30, hi: 100, basis: 'Cirka 15 armaturer per trapphus.' }, refs: [el(12, 'Trapphus förses med armaturer')] }),
    post('7.2', 'Hissmaskin', 1, 'st', 0, { lvl: 'EXT', refs: [el(28, 'Hissmaskin levereras av annan'), OBJ] }),
    post('10.1', 'Arbetsledning och samordning', null, '%', 0.1, { lvl: 'A', pctOf: { secs: ['1', '2', '5', '6'], label: 'moment 1–6' }, refs: [{ d: 'af', p: 17, q: 'Entreprenören samordnar arbetet' }] }),
  ],
  settings: [], crew: { mont: 4, hoursPerWeek: 40 },
  flags: [
    { id: 'f1', kind: 'saknas', title: 'Ritning över källaren saknas', desc: 'Beskrivningen hänvisar till en ritning som inte följer med.', refs: [el(28, 'se ritning E-0-01')], posts: ['5.1'] },
    { id: 'f2', kind: 'saknas', title: 'Arbetstider framgår inte', desc: 'Tider för tyst arbete anges inte.', refs: [{ d: 'af', p: 17, q: 'Arbetstider enligt beställaren' }], posts: [] },
    { id: 'f3', kind: 'motstrid', title: 'Antalet hus går isär', desc: 'Listan och beskrivningen anger olika antal.', refs: [OBJ], posts: ['1.1'] },
    { id: 'f8', kind: 'notering', title: 'Kulverten är trång', desc: 'Arbetet kräver avstängning.', refs: [{ d: 'kut', p: 1, q: 'Fri höjd 1,9 m' }], posts: ['5.1'] },
    { id: 'f9', kind: 'notering', title: 'Boende är kvar under arbetet', desc: 'Lägenheterna är bebodda.', refs: [{ d: 'af', p: 17, q: 'Boende är kvar' }], posts: [] },
  ],
  krav: [
    { id: 'k1', text: 'Lägenhetscentraler monteras i hallen.', cat: 'arbete', status: 'kalkyl', refs: [el(24, 'Centralen monteras i hallen')], posts: ['1.3'] },
    { id: 'k2', text: 'Beställaren tömmer kulverten.', cat: 'arbete', status: 'ej', refs: [{ d: 'kut', p: 1, q: 'Kulverten töms' }] },
  ],
  checklist: [],
  tables: [{ id: 'hus', title: 'Hus', cols: [{ k: 'hus', label: 'Hus' }, { k: 'n', label: 'Antal', num: true }], rows: [{ id: 'h1', cells: { hus: 'Hus 1', n: 82 }, refs: [OBJ], posts: ['1.3'] }] }],
  products: [{ id: 'L1', code: 'L1', name: 'Armatur för trapphus', q: 60, unit: 'st', lvl: 'A', refs: [el(12, 'Trapphus förses med armaturer')], posts: ['6.3'] }],
  overview: { scopeIn: [], scopeOut: [], lead: '' }, reading: { rows: [], steps: [], summary: [] }, fill: [],
  anbud: {
    title: 'Anbudsformulär', docTitle: 'Anbudsformulär', recipient: '', exports: [],
    sections: [{ id: 's1', title: 'Priser', fields: [
      { id: 'A1', label: 'Anbudssumma', kind: 'price', unit: 'kr', src: { d: 'af', p: 20, q: 'Anbudssumma' } },
      { id: 'A2', label: 'Vite per vecka', kind: 'readonly', value: '50 000 kr', src: { d: 'af', p: 20, q: 'Vite per vecka' }, valueSrc: { d: 'af', p: 21, q: '50 000 kr' } },
    ] }],
  },
  copy: {}, search: { suggest: [] },
}

/** The invented project with counts of the drawings: for each post, the button's number as the drawings' or the post's own,
 * and how many of each label stand on each sheet, as pipeline/drawings.py writes them. None is a sheet nobody counted. */
export function withCounts(posts: Record<string, { taken: boolean; labels: Record<string, Record<string, number>>; none?: string }>): ProjectBundle {
  const at = (sheet: string) => { const [d, p] = sheet.split(':'); return { d, p: Number(p) } }
  const rows = Object.entries(posts).flatMap(([nr, { taken, labels, none }], x) => [
    ...Object.entries(labels).map(([what, sheets], y) => ({
      cells: { what, n: Object.values(sheets).reduce((a, n) => a + n, 0) } as Record<string, string | number>, lvl: taken ? 'R' as const : 'A' as const, posts: [nr],
      refs: Object.entries(sheets).map(([sheet, n]) => ({ ...at(sheet), r: Array.from({ length: n }, (_, i): Rect => [i, 10 * x + y, 1, 1]) })),
    })),
    ...(none ? [{ cells: {}, posts: [nr], refs: [at(none)] }] : []),
  ])
  const table = { id: 'drawing-counts', title: 'Räknat ur ritning', cols: [], rows: rows.map((r, i) => ({ id: String(i + 1), ...r })) }
  return { ...invented, tables: [...invented.tables, table] }
}

/** A citation of a page, which the server keeps the picture of. */
export const cited = ({ d, p, q = '' }: Ref): Cited => ({ d, p, q, line: 0, endLine: 0, name: `${d}-${p}.webp`, boxes: [], ar: 1.414, ocr: false })
/** The server's answer for b as an editor gets it, with the quantities in `set` corrected (api/review.py, calculate): the
 * shares are worked out last, a post with no quantity waits for one, and each page b cites is kept. */
export function answered(b: ProjectBundle, set: Record<string, number> = {}): Review {
  const done: Record<string, ReviewPost> = {}
  const sum = (ps: ReviewPost[]) => ps.reduce((a, p) => a + p.h, 0)
  for (const p of [...b.posts].sort((x, y) => Number(x.unit === '%') - Number(y.unit === '%'))) {
    const included = !p.outside && p.lvl !== 'EXT', corrected = p.nr in set, share = p.unit === '%'
    const q = share ? sum(Object.values(done).filter((x) => p.pctOf?.secs?.includes(x.sec) || p.pctOf?.posts?.includes(x.nr))) : corrected ? set[p.nr] : p.q
    const counts = included && (corrected || (p.lvl !== 'SP' && p.lvl !== 'SM'))
    done[p.nr] = { ...p, q, h: counts ? (q ?? 0) * p.t : 0, included, corrected, whole: p.unit === 'st', original: p.q, missing: included && !share && (p.lvl === 'SM' || !p.q) }
  }
  const posts = b.posts.map((p) => done[p.nr])
  const refs = [...b.posts.flatMap((p) => [...p.refs, ...(p.qtyRefs ?? [])]), ...[...b.flags, ...b.krav, ...b.products, ...b.tables.flatMap((t) => t.rows)].flatMap((x) => x.refs ?? [])]
  return {
    role: 'editor', revision: 'r1', approved: false, attempt: 'a1', blocked: posts.filter((p) => p.missing && !p.corrected).map((p) => p.nr), hours: sum(posts), posts,
    products: b.products, sources: refs.map(cited), history: [], name: b.meta.name, krav: b.krav, flags: b.flags, checklist: b.checklist,
  }
}
