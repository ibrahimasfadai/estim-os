/**
 * Data check for the Fågeln bundle. Run: bun src/projects/fageln/check.ts [fallbackLinesDir]
 * - every quote resolves on public/b/fageln/lines/<doc>.json (or on <fallbackLinesDir>/<doc>.json while the
 *   pipeline output is missing)
 * - totals (17 posts, 67,7 h), post refs, ids, forbidden words, kronor only in the anbud grant quote
 */
import type { LinesFile, ProjectBundle, Ref } from '../../types/bundle'
import { resolveQuote } from '../../lib/refs'
import { computeCalc } from '../../lib/calc'
import bundle from './index'

// Bun runtime, declared locally so the app tsconfig needs no node/bun types.
declare const Bun: { file(p: string): { exists(): Promise<boolean>; json(): Promise<unknown> }; argv: string[] }
declare const process: { exit(code: number): never }

const b: ProjectBundle = bundle
const root = new URL('../../../', import.meta.url).pathname
const fallback = Bun.argv[2]
const errors: string[] = []
const warn: string[] = []

async function loadLines(doc: string): Promise<{ lines: LinesFile; from: string } | null> {
  const main = `${root}public/b/fageln/lines/${doc}.json`
  if (await Bun.file(main).exists()) return { lines: (await Bun.file(main).json()) as LinesFile, from: 'pipeline' }
  if (fallback) {
    const f = `${fallback}/${doc}.json`
    if (await Bun.file(f).exists()) return { lines: (await Bun.file(f).json()) as LinesFile, from: 'fallback' }
  }
  return null
}

// ---- collect every ref with where it is used
const refs: { where: string; r: Ref }[] = []
const add = (where: string, rs: Ref[] | undefined) => (rs ?? []).forEach((r) => refs.push({ where, r }))
b.posts.forEach((p) => { add(`post ${p.nr}`, p.refs); add(`post ${p.nr} qty`, p.qtyRefs) })
b.questions.forEach((q) => add(`fråga ${q.id}`, q.refs))
b.risks.forEach((r) => add(`risk ${r.id}`, r.refs))
b.flags.forEach((f) => add(`flagga ${f.id}`, f.refs))
b.krav.forEach((k) => add(`krav ${k.id}`, k.refs))
b.checklist.forEach((c) => add(`check ${c.id}`, c.refs))
b.products.forEach((p) => add(`produkt ${p.id}`, p.refs))
b.fill.forEach((f) => f.src && add(`fill ${f.k}`, [f.src]))
b.anbud.sections.forEach((s) => { if (s.quote) add(`anbud ${s.id}`, [s.quote.ref]); s.fields?.forEach((f) => f.src && add(`anbud ${f.id}`, [f.src])) })

const docIds = new Set(b.docs.map((d) => d.id))
const cache = new Map<string, { lines: LinesFile; from: string } | null>()
const sources = new Set<string>()
let resolved = 0
for (const { where, r } of refs) {
  if (!docIds.has(r.d)) { errors.push(`${where}: okänt dokument ${r.d}`); continue }
  const doc = b.docs.find((d) => d.id === r.d)!
  if (r.p < 1 || r.p > doc.pages.length) { errors.push(`${where}: ${r.d} s. ${r.p} finns inte`); continue }
  if (!r.q) continue
  if (!cache.has(r.d)) cache.set(r.d, await loadLines(r.d))
  const L = cache.get(r.d)
  if (!L) { warn.push(`${where}: inga rader för ${r.d}, citatet kan inte kontrolleras`); continue }
  sources.add(`${r.d}:${L.from}`)
  if (resolveQuote(L.lines, r.p, r.q)) resolved++
  else errors.push(`${where}: citatet hittas inte på ${r.d} s. ${r.p}: "${r.q}"`)
}

// ---- ids and links
const nrs = new Set(b.posts.map((p) => p.nr))
const qids = new Set(b.questions.map((q) => q.id))
const linkPosts = (where: string, ps: string[] | undefined) => (ps ?? []).forEach((n) => { if (!nrs.has(n)) errors.push(`${where}: okänd post ${n}`) })
b.questions.forEach((q) => linkPosts(`fråga ${q.id}`, q.posts))
b.risks.forEach((r) => { linkPosts(`risk ${r.id}`, r.posts); if (r.q && !qids.has(r.q)) errors.push(`risk ${r.id}: okänd fråga ${r.q}`) })
b.flags.forEach((f) => { linkPosts(`flagga ${f.id}`, f.posts); if (f.q && !qids.has(f.q)) errors.push(`flagga ${f.id}: okänd fråga ${f.q}`) })
b.krav.forEach((k) => linkPosts(`krav ${k.id}`, k.posts))
b.checklist.forEach((c) => linkPosts(`check ${c.id}`, c.posts))
b.products.forEach((p) => linkPosts(`produkt ${p.id}`, p.posts))
b.posts.forEach((p) => {
  if (!b.sections.some((s) => s.k === p.sec)) errors.push(`post ${p.nr}: okänt moment ${p.sec}`)
  if (!p.refs.length) errors.push(`post ${p.nr}: saknar källa`)
  if (p.lvl === 'A' && !p.norm && !p.basis) errors.push(`post ${p.nr}: Antagen utan grund`)
})
b.docs.forEach((d) => { const f = b.files.find((x) => x.doc === d.id); if (!f) errors.push(`doc ${d.id}: saknas i files`); else if (f.pages !== d.pages.length) errors.push(`doc ${d.id}: ${d.pages.length} sidor, files säger ${f.pages}`) })

// ---- totals
const calc = computeCalc(b, { overrides: {}, settings: {}, reviewed: {}, pageReviewed: {}, accepted: {}, sent: {}, anbud: {}, checklist: {} })
const total = Math.round(calc.total * 10) / 10
if (b.posts.length !== 17) errors.push(`${b.posts.length} poster, väntat 17`)
if (total !== 67.7) errors.push(`totalt ${total} h, väntat 67,7 h`)

// ---- words and kronor
const grant = b.anbud.sections.find((s) => s.quote)?.quote?.text ?? ''
const text = JSON.stringify(b, (k, v) => (k === 'quote' && typeof v === 'object' ? undefined : v))
const forbidden = /prototyp|exempel|\bdemo\b|kommer snart|placeholder|\[[A-ZÅÄÖ .]+\]|volt|wikells|konstruktör|todo|bilia|södertälje|släpvagnen|baggen|karolina|teoge|sömlöst|kraftfull|revolutionerande|låt oss|!/gi
for (const m of text.matchAll(/För /g)) errors.push(`"För " vid …${text.slice(Math.max(0, m.index! - 40), m.index! + 40)}…`)
for (const m of text.matchAll(forbidden)) errors.push(`förbjudet ord: "${m[0]}" vid …${text.slice(Math.max(0, m.index! - 40), m.index! + 40)}…`)
for (const m of text.matchAll(/\d[\d\s ]*\s?(kr|kronor|SEK)\b/gi)) errors.push(`kronor utanför citat: "${m[0]}"`)
if (/kr/.test(grant)) warn.push('bidragscitatet innehåller belopp')

// ---- report
const secs = calc.sections.map((s) => `${s.k} ${Math.round(s.h * 10) / 10} h`).join(' · ')
console.log(`Fågeln: ${b.posts.length} poster, ${total} h (${secs}), ${Math.round((total / 14) * 10) / 10} h per laddpunkt`)
console.log(`Citat: ${resolved} av ${refs.filter((x) => x.r.q).length} hittade. Rader: ${[...sources].join(', ') || 'inga'}`)
warn.forEach((w) => console.log('VARNING ' + w))
errors.forEach((e) => console.log('FEL ' + e))
if (errors.length) process.exit(1)
console.log('OK')
