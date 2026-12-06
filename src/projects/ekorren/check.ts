/**
 * Ekorren bundle check: every quote resolves on its page, rects lie on the page, posts referenced exist,
 * totals and counts. Run from the repo root: bun src/projects/ekorren/check.ts [linesDir]
 * linesDir defaults to public/b/ekorren/lines (pipeline output).
 */
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { LinesFile, Ref } from '../../types/bundle'
import { resolveQuote } from '../../lib/refs'
import { computeCalc } from '../../lib/calc'
import { emptyProj } from '../../state/store'
import b, { TOTAL } from './index'
import { COUNTS } from './posts'

const dir = process.argv[2] ?? join(process.cwd(), 'public/b/ekorren/lines')
const cache = new Map<string, LinesFile | null>()
const lines = (d: string) => {
  if (!cache.has(d)) { const f = join(dir, `${d}.json`); cache.set(d, existsSync(f) ? JSON.parse(readFileSync(f, 'utf8')) : null) }
  return cache.get(d)!
}

const refs: { where: string; r: Ref }[] = []
const add = (where: string, rs: (Ref | undefined)[] | undefined) => (rs ?? []).forEach((r) => r && refs.push({ where, r }))
for (const p of b.posts) { add(`post ${p.nr}`, p.refs); add(`post ${p.nr} qty`, p.qtyRefs) }
for (const q of b.questions) add(`question ${q.id}`, q.refs)
for (const r of b.risks) add(`risk ${r.id}`, r.refs)
for (const t of b.terms) add(`term ${t.id}`, [t.ref])
for (const f of b.flags) add(`flag ${f.id}`, f.refs)
for (const k of b.krav) add(`krav ${k.id}`, k.refs)
for (const c of b.checklist) add(`check ${c.id}`, c.refs)
for (const t of b.tables) for (const row of t.rows) add(`table ${t.id}:${row.id}`, row.refs)
for (const p of b.products) add(`product ${p.id}`, p.refs)
for (const f of b.fill) add(`fill ${f.k}`, [f.src])
for (const s of b.anbud.sections) { add(`anbud ${s.id}`, s.quote ? [s.quote.ref] : []); for (const f of s.fields ?? []) add(`anbud ${f.id}`, [f.src]) }

const errors: string[] = []
const warn: string[] = []
const docIds = new Set(b.docs.map((d) => d.id))
let quotes = 0, ok = 0, noLines = 0
for (const { where, r } of refs) {
  const doc = b.docs.find((d) => d.id === r.d)
  if (!doc || !docIds.has(r.d)) { errors.push(`${where}: unknown doc ${r.d}`); continue }
  if (r.p < 1 || r.p > doc.pages.length) { errors.push(`${where}: ${r.d} p${r.p} out of range (${doc.pages.length})`); continue }
  for (const rc of r.r ?? []) if (rc[0] < 0 || rc[1] < 0 || rc[0] + rc[2] > 100 || rc[1] + rc[3] > 100) errors.push(`${where}: rect off page ${JSON.stringify(rc)}`)
  if (!r.q) continue
  quotes++
  const L = lines(r.d)
  if (!L) { noLines++; continue }
  const got = resolveQuote(L, r.p, r.q)
  if (got && got.length) ok++
  else errors.push(`${where}: quote not found on ${r.d} p${r.p}: "${r.q}"`)
}

// posts referenced from content exist
const nrs = new Set(b.posts.map((p) => p.nr))
const chk = (where: string, ps?: string[]) => (ps ?? []).forEach((n) => { if (!nrs.has(n)) errors.push(`${where}: unknown post ${n}`) })
b.questions.forEach((q) => chk(`question ${q.id}`, q.posts)); b.risks.forEach((r) => chk(`risk ${r.id}`, r.posts))
b.flags.forEach((f) => chk(`flag ${f.id}`, f.posts)); b.krav.forEach((k) => chk(`krav ${k.id}`, k.posts))
b.checklist.forEach((c) => chk(`check ${c.id}`, c.posts)); b.products.forEach((p) => chk(`product ${p.id}`, p.posts))
b.tables.forEach((t) => t.rows.forEach((r) => chk(`table ${t.id}`, r.posts)))
// every post has a source and a norm or a basis (or a stated time)
for (const p of b.posts) {
  if (!p.refs.length) errors.push(`post ${p.nr}: no refs`)
  if (!p.norm && !p.basis && !p.pctOf && p.lvl !== 'EXT' && p.nr !== '9.8') errors.push(`post ${p.nr}: no norm or basis`)
}
// pages arrays match the pipeline
const reg = JSON.parse(readFileSync(join(process.cwd(), 'pipeline/projects/ekorren.json'), 'utf8'))
for (const d of reg.docs) { const bd = b.docs.find((x) => x.id === d.id); if (!bd) errors.push(`doc ${d.id} missing`); else if (d.pages && bd.pages.length !== d.pages) errors.push(`doc ${d.id}: ${bd.pages.length} pages, pipeline ${d.pages}`) }
// forbidden words anywhere in the bundle text
const text = JSON.stringify(b)
for (const w of [/prototyp/i, /exempel/i, /\bdemo\b/i, /kommer snart/i, /placeholder/i, /\[[A-ZÅÄÖ .]{3,}\]/, /volt/i, /wikells/i, /konstruktör/i, /baggen/i, /tulegatan/i, /frejgatan/i, /teoge/i, /\bMCK\b/, /bilia/i, /södertälje/i, /släpvagnen/i, /karolinag/i, /TODO/, /För [A-ZÅÄÖ]/, /schablon/i, /sömlöst|kraftfull|revolutionerande|låt oss/i, /!/])
  if (w.test(text)) errors.push(`forbidden pattern ${w} in bundle: …${text.slice(Math.max(0, text.search(w) - 40), text.search(w) + 40)}…`)
// kronor only inside AF terms / quoted AF text
const kr = [...text.matchAll(/\d[\d  ]*\s?kr(?![a-zåäöA-ZÅÄÖ])/g)].map((m) => m[0])
const allowed = new Set<string>()
for (const t of b.terms) for (const m of (t.quote + ' ' + (t.ref.q ?? '')).matchAll(/\d[\d  ]*\s?kr(?![a-zåäöA-ZÅÄÖ])/g)) allowed.add(m[0])
for (const s of b.anbud.sections) if (s.quote) for (const m of (s.quote.text + ' ' + (s.quote.ref.q ?? '')).matchAll(/\d[\d  ]*\s?kr(?![a-zåäöA-ZÅÄÖ])/g)) allowed.add(m[0])
for (const m of kr) if (!allowed.has(m)) errors.push(`kronor outside AF quote: ${m}`)

// totals via the app's own engine
const calc = computeCalc(b, emptyProj())
const sec = Object.fromEntries(calc.sections.map((s) => [s.k, Math.round(s.h * 10) / 10]))
const flats = calc.sections.filter((s) => ['1', '2', '3', '4'].includes(s.k)).reduce((a, s) => a + s.h, 0)
if (Math.abs(calc.total - TOTAL) > 0.5) errors.push(`engine total ${calc.total} differs from bundle default ${TOTAL}`)
const weeks = b.anbud.sections.find((s) => s.id === 'veckor')!.fields!.map((f) => f.value)
const expectWeeks = ['9 veckor', '10 veckor', '12 veckor', '11 veckor', '4 veckor']
if (weeks.join() !== expectWeeks.join()) warn.push(`weeks per etapp: ${weeks.join(', ')} (expected ${expectWeeks.join(', ')})`)
const p98 = calc.posts['9.8']
if (!(p98.h === 4 && b.posts.find((p) => p.nr === '9.8')!.lvl === 'B')) errors.push('9.8 must be 4 h Bekräftad')

console.log(`Ekorren: ${b.posts.length} posts in ${b.sections.length} moment, ${b.questions.length} questions, ${b.risks.length} risks, ${b.terms.length} terms, ${b.flags.length} flags, ${b.krav.length} krav, ${b.checklist.length} checks, ${b.tables.length} tables`)
console.log(`Counts: ${JSON.stringify(COUNTS)}`)
console.log(`Total ${calc.total.toFixed(1)} h · flats ${flats.toFixed(1)} h = ${(flats / 82).toFixed(1)} h/lgh · total/lgh ${(calc.total / 82).toFixed(1)} · stated (B+R) ${calc.stated.toFixed(0)} h · weeks ${calc.weeks} at ${calc.mont} mont`)
console.log(`Sections: ${JSON.stringify(sec)}`)
console.log(`Typrum base ${(calc.posts['2.8'].base ?? 0).toFixed(1)} · tillägg ${calc.posts['2.8'].h.toFixed(1)} · serie ${calc.posts['2.9'].h.toFixed(1)} · arbetsledning ${calc.posts['10.1'].h.toFixed(1)}`)
const st10 = emptyProj(); st10.overrides['2.9'] = { t: -0.1 }
console.log(`Seriefaktor −10 %: total ${computeCalc(b, st10).total.toFixed(1)} h`)
console.log(`Weeks per etapp: ${weeks.join(', ')}`)
console.log(`Quotes: ${ok}/${quotes} resolved${noLines ? `, ${noLines} without lines file (${dir})` : ''}`)
for (const w of warn) console.log('WARN ' + w)
for (const e of errors) console.log('ERR  ' + e)
process.exit(errors.length ? 1 : 0)
