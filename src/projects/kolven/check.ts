/**
 * Kolven bundle check (run with bun): quotes resolve on the anonymised text layer, page counts, qFrom against the
 * pipeline's symbol counts, totals, area split, counts and forbidden words.
 *   bun src/projects/kolven/check.ts [--lines <dir>] [--sym <dir>]
 * Defaults: public/b/kolven/lines and public/b/kolven/sym.
 */
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import bundle from './index'
import { AREAS, COMMON } from './posts'
import { computeCalc } from '../../lib/calc'
import { resolveQuote } from '../../lib/refs'
import type { LinesFile, Ref, SymFile } from '../../types/bundle'
import type { ProjState } from '../../state/store'

const ROOT = fileURLToPath(new URL('../../..', import.meta.url))
const arg = (k: string, d: string) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d }
const LINES = arg('--lines', join(ROOT, 'public/b/kolven/lines'))
const SYM = arg('--sym', join(ROOT, 'public/b/kolven/sym'))
const errors: string[] = []
const warn: string[] = []
const b = bundle

// ---------- docs and page counts
const reg = JSON.parse(readFileSync(join(ROOT, 'pipeline/projects/kolven.json'), 'utf8')) as { docs: { id: string; pages: number | null }[] }
const docIds = new Set(b.docs.map((d) => d.id))
if (b.docs.length !== 102) errors.push(`docs: ${b.docs.length}, expected 102`)
for (const r of reg.docs) {
  const d = b.docs.find((x) => x.id === r.id)
  if (!d) { errors.push(`doc missing: ${r.id}`); continue }
  const want = r.pages ?? b.files.find((f) => f.doc === r.id)?.pages ?? 1
  if (d.pages.length !== want) errors.push(`doc ${r.id}: ${d.pages.length} pages, registry ${want}`)
}
for (const f of b.files) if (f.doc && !docIds.has(f.doc)) errors.push(`file ${f.name} -> unknown doc ${f.doc}`)
const manifestPath = join(ROOT, 'public/b/kolven/manifest.json')
if (existsSync(manifestPath)) {
  const m = JSON.parse(readFileSync(manifestPath, 'utf8')) as { docs: Record<string, { pages: number }> }
  for (const d of b.docs) { const md = m.docs[d.id]; if (!md) warn.push(`manifest has no ${d.id}`); else if (md.pages !== d.pages.length) errors.push(`manifest ${d.id}: ${md.pages} pages, bundle ${d.pages.length}`) }
}

// ---------- refs
const linesCache = new Map<string, LinesFile | null>()
const lines = (doc: string) => {
  if (!linesCache.has(doc)) { const p = join(LINES, `${doc}.json`); linesCache.set(doc, existsSync(p) ? JSON.parse(readFileSync(p, 'utf8')) : null) }
  return linesCache.get(doc)!
}
const symFiles = new Map<string, SymFile>()
if (existsSync(SYM)) for (const f of readdirSync(SYM)) if (f.endsWith('.json')) symFiles.set(f.replace(/\.json$/, ''), JSON.parse(readFileSync(join(SYM, f), 'utf8')))
const symCounts: Record<string, Record<string, number>> = {}
for (const [doc, f] of symFiles) { const c: Record<string, number> = {}; for (const bx of f.boxes) { const code = f.legend[bx[4]]?.code; if (code) c[code] = (c[code] ?? 0) + 1 } symCounts[doc] = c }

let nRefs = 0, nQuotes = 0, nResolved = 0
const unresolved: string[] = []
function checkRef(r: Ref, where: string) {
  nRefs++
  const d = b.docs.find((x) => x.id === r.d)
  if (!d) { errors.push(`${where}: unknown doc ${r.d}`); return }
  if (r.p < 1 || r.p > d.pages.length) { errors.push(`${where}: ${r.d} p${r.p} out of range`); return }
  if (r.q) {
    nQuotes++
    const L = lines(r.d)
    if (!L) { warn.push(`${where}: no lines for ${r.d}`); return }
    if (resolveQuote(L, r.p, r.q)) nResolved++
    else unresolved.push(`${where}: ${r.d} p${r.p} "${r.q}"`)
  }
  if (r.sym && symFiles.has(r.d)) {
    for (const c of r.sym.codes) if (!symCounts[r.d]?.[c]) warn.push(`${where}: sym ${r.d} has no code ${c}`)
  }
}
for (const p of b.posts) { p.refs.forEach((r) => checkRef(r, `post ${p.nr}`)); p.qtyRefs?.forEach((r) => checkRef(r, `post ${p.nr} qty`)) }
b.questions.forEach((q) => q.refs.forEach((r) => checkRef(r, `fråga ${q.n}`)))
b.risks.forEach((x) => x.refs.forEach((r) => checkRef(r, `risk ${x.id}`)))
b.terms.forEach((t) => { checkRef(t.ref, `villkor ${t.id}`); if (t.ref.q !== t.quote) warn.push(`villkor ${t.id}: quote differs from ref.q`) })
b.flags.forEach((f) => f.refs.forEach((r) => checkRef(r, `flagga ${f.id}`)))
b.krav.forEach((k) => k.refs.forEach((r) => checkRef(r, `krav ${k.id}`)))
b.checklist.forEach((c) => c.refs?.forEach((r) => checkRef(r, `checklista ${c.id}`)))
b.tables.forEach((t) => t.rows.forEach((row) => row.refs?.forEach((r) => checkRef(r, `tabell ${t.id}:${row.id}`))))
b.fill.forEach((f) => f.src && checkRef(f.src, `fill ${f.k}`))
b.anbud.sections.forEach((s) => { s.fields?.forEach((f) => f.src && checkRef(f.src, `anbud ${f.id}`)); if (s.quote) checkRef(s.quote.ref, `anbud ${s.id} citat`) })

// ---------- posts, qFrom, cross references
const nrs = new Set(b.posts.map((p) => p.nr))
for (const p of b.posts) {
  if (!p.norm && !p.basis && !p.pctOf) errors.push(`post ${p.nr}: no norm and no basis`)
  if (!p.refs.length) errors.push(`post ${p.nr}: no refs`)
  if (p.qFrom) {
    const c = symCounts[p.qFrom.doc]
    if (c) { const n = p.qFrom.codes.reduce((a, k) => a + (c[k] ?? 0), 0); if (n !== p.q) errors.push(`post ${p.nr}: q ${p.q}, sym ${p.qFrom.doc} [${p.qFrom.codes}] = ${n}`) }
    else warn.push(`post ${p.nr}: no sym file for ${p.qFrom.doc}`)
  }
  if (p.area) { const s = Object.values(p.area).reduce((a, v) => a + v, 0); if (Math.abs(s - 1) > 0.002) errors.push(`post ${p.nr}: area shares sum ${s.toFixed(3)}`) }
}
const xref = (list: string[] | undefined, where: string) => list?.forEach((n) => { if (!nrs.has(n)) errors.push(`${where}: unknown post ${n}`) })
b.questions.forEach((q) => xref(q.posts, `fråga ${q.n}`)); b.risks.forEach((r) => xref(r.posts, `risk ${r.id}`)); b.flags.forEach((f) => xref(f.posts, `flagga ${f.id}`))
b.krav.forEach((k) => xref(k.posts, `krav ${k.id}`)); b.checklist.forEach((c) => xref(c.posts, `checklista ${c.id}`)); b.tables.forEach((t) => t.rows.forEach((r) => xref(r.posts, `tabell ${t.id}`)))
const qids = new Set(b.questions.map((q) => q.id))
;[...b.risks, ...b.flags].forEach((x) => { if (x.q && !qids.has(x.q)) errors.push(`${x.id}: unknown question ${x.q}`) })

// symbol tables against sym counts
for (const t of b.tables) for (const row of t.rows) {
  const r = row.refs?.[0]
  if (r?.sym && symCounts[r.d]) { const n = r.sym.codes.reduce((s, c) => s + (symCounts[r.d][c] ?? 0), 0); if (n !== row.cells.antal) warn.push(`tabell ${t.id}: ${row.id} ${row.cells.antal}, sym ${n}`) }
}

// ---------- totals
const EMPTY: ProjState = { overrides: {}, settings: {}, reviewed: {}, pageReviewed: {}, accepted: {}, sent: {}, anbud: {}, checklist: {} }
const calc = computeCalc(b, EMPTY, symCounts)
const base = b.posts.filter((p) => !p.outside)
const count = (cond: boolean, msg: string) => { if (!cond) errors.push(msg) }
count(b.sections.length === 12, `sections ${b.sections.length}`)
count(base.length === 80, `base posts ${base.length}`)
count(Math.abs(calc.total - 4343) <= 2, `total ${calc.total.toFixed(1)} h, expected 4 343 ± 2`)
count(Math.abs(calc.stated - 1543) <= 15, `B+R ${calc.stated.toFixed(1)} h, expected ≈ 1 543`)
count(b.questions.length === 12, `questions ${b.questions.length}`)
count(b.risks.length === 12, `risks ${b.risks.length}`)
count(b.flags.filter((f) => f.kind === 'saknas').length === 6, 'saknas != 6')
count(b.flags.filter((f) => f.kind === 'motstrid').length === 11, 'motstrid != 11')
count(b.posts.filter((p) => p.noDrawing).length === 24, `noDrawing ${b.posts.filter((p) => p.noDrawing).length}`)

// ---------- area split
const target: Record<string, number> = { platverkstad: 703, serviceverkstad: 1229, 'forsaljning-volvo': 886, 'forsaljning-nissan': 443, 'forsaljning-begagnat': 443, lager: 269, plan2: 370 }
const area: Record<string, number> = {}; let commonH = 0; const specific: Record<string, number> = {}
for (const p of b.posts) {
  const c = calc.posts[p.nr]; if (!c.inTotal) continue
  const isCommon = p.area === COMMON || JSON.stringify(p.area) === JSON.stringify(COMMON)
  if (isCommon) commonH += c.h
  for (const [k, v] of Object.entries(p.area ?? {})) { area[k] = (area[k] ?? 0) + c.h * v; if (!isCommon) specific[k] = (specific[k] ?? 0) + c.h * v }
}
const solved = Object.fromEntries(AREAS.map((a) => [a.id, Math.round(((target[a.id] - (specific[a.id] ?? 0)) / commonH) * 1000) / 1000]))

// ---------- forbidden words
const text = JSON.stringify(b)
const FORBID = [/prototyp/i, /exempel/i, /\bdemo\b/i, /kommer snart/i, /placeholder/i, /\[[A-ZÅÄÖ .]{3,}\]/, /volt/i, /wikells/i, /konstruktör/i, /TODO/, /\bFör [A-ZÅÄÖ]/, /bilia/i, /södertälje/i, /släpvagnen/i, /baggen/i, /karolinagården/i, /teoge/i, /sömlöst|kraftfull|revolution|låt oss/i, /!/, /\bkr\b\s*\d|\d\s*kr\b|kronor/]
for (const re of FORBID) { const m = text.match(re); if (m) { const i = text.indexOf(m[0]); const ctx = text.slice(Math.max(0, i - 60), i + 60); (re.source.includes('kronor') ? warn : errors).push(`forbidden ${re}: …${ctx}…`) } }

// ---------- report
const r1 = (n: number) => Math.round(n * 10) / 10
console.log(`total ${r1(calc.total)} h · B+R ${r1(calc.stated)} h (B ${r1(calc.seg.B)}, R ${r1(calc.seg.R)}, A ${r1(calc.seg.A)}) · outside ${r1(calc.outside)} h · weeks ${calc.weeks}`)
console.log('sections: ' + calc.sections.map((s) => `${s.k} ${r1(s.h)}`).join(' · '))
console.log('% posts: ' + ['12.1', '12.2', '12.3', '12.4'].map((n) => `${n} ${calc.posts[n].q}→${r1(calc.posts[n].h)}`).join(' · '))
console.log('area h: ' + AREAS.map((a) => `${a.id} ${Math.round(area[a.id] ?? 0)}/${target[a.id]}`).join(' · '))
console.log('COMMON solved: ' + JSON.stringify(solved) + ` (sum ${Object.values(solved).reduce((a, v) => a + v, 0).toFixed(3)})`)
console.log('anbud riktpris: ' + b.anbud.sections.find((s) => s.id === 'riktpris')!.fields!.map((f) => `${f.id}=${f.hours ?? ''}`).join(' '))
console.log(`refs ${nRefs} · quotes ${nQuotes} · resolved ${nResolved} · unresolved ${unresolved.length} · lines dir ${LINES}${existsSync(LINES) ? '' : ' (missing)'} · sym files ${symFiles.size}`)
if (symFiles.size) for (const [doc, c] of Object.entries(symCounts)) console.log(`  sym ${doc}: ` + Object.entries(c).sort((x, y) => y[1] - x[1]).map(([k, v]) => `${k} ${v}`).join(', '))
unresolved.forEach((u) => console.log('UNRESOLVED ' + u))
;[...new Set(warn)].forEach((w) => console.log('WARN ' + w))
errors.forEach((e) => console.log('ERROR ' + e))
console.log(errors.length || unresolved.length ? `FAIL: ${errors.length} errors, ${unresolved.length} unresolved` : 'OK')
process.exit(errors.length || unresolved.length ? 1 : 0)
