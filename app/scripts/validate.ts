/**
 * Validator for the three project bundles and everything that ships. Run: bun run validate
 * Exits 1 when any error is found. Warnings are printed but do not fail the run.
 *
 * Checks:
 *  totals   computeCalc totals per project
 *  refs     every Ref: doc exists, page in range, quote resolves, sym codes and presets exist
 *  qfrom    qFrom box count equals post.q
 *  posts    every post has refs/qtyRefs, or lvl 'A' with a basis; links between posts, flags, krav
 *  docs     docs[].pages.length equals the manifest; every registry doc is in docs
 *  files    files[] equals the drop folder contents (~/Desktop/estim-demo/<meta.name>/)
 *  words    forbidden words in src, bundle text, lines/tables JSON, dist and drop-folder names
 *  deny     private deny-list regexes (~/estim-demo-private/redact.*.json); matched text is never printed
 *  kronor   kronor outside quoted AF text; masked docs must carry no kronor in their text layer
 */
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { extname, join, relative } from 'node:path'
import { homedir } from 'node:os'
import { spawnSync } from 'node:child_process'
import type { LinesFile, Manifest, ProjectBundle, ProjectId, Ref, SymFile } from '../src/types/bundle'
import { resolveQuote } from '../src/lib/refs'
import { computeCalc } from '../src/lib/calc'

const ROOT = join(import.meta.dirname, '..')
const PRIVATE = process.env.ESTIM_PRIVATE ?? join(homedir(), 'estim-demo-private')
const DROP = process.env.ESTIM_DROP ?? join(homedir(), 'Desktop', 'estim-demo')
const IDS: ProjectId[] = ['kolven', 'ekorren', 'fageln']

/* ------------------------------------------------------------------ reporting */
type Group = 'load' | 'totals' | 'refs' | 'qfrom' | 'posts' | 'docs' | 'files' | 'words' | 'comments' | 'deny' | 'kronor'
const GROUPS: Group[] = ['load', 'totals', 'refs', 'qfrom', 'posts', 'docs', 'files', 'words', 'deny', 'kronor', 'comments']
const errors: { g: Group; where: string; msg: string }[] = []
const warnings: { g: Group; where: string; msg: string }[] = []
const info: string[] = []
const err = (g: Group, where: string, msg: string) => errors.push({ g, where, msg })
const warn = (g: Group, where: string, msg: string) => warnings.push({ g, where, msg })
const clip = (s: string, n = 70) => (s.length > n ? s.slice(0, n - 1) + '…' : s)
const rel = (p: string) => (p.startsWith(ROOT) ? relative(ROOT, p) : p.replace(homedir(), '~'))
const nfc = (s: string) => s.normalize('NFC')

/* ------------------------------------------------------------------ io helpers */
const readJson = <T,>(p: string): T | null => {
  try { return JSON.parse(readFileSync(p, 'utf8')) as T } catch { return null }
}
function walkFiles(dir: string, out: string[] = []): string[] {
  if (!existsSync(dir)) return out
  for (const name of readdirSync(dir)) {
    if (name.startsWith('.')) continue
    const p = join(dir, name)
    const s = statSync(p)
    if (s.isDirectory()) walkFiles(p, out)
    else out.push(p)
  }
  return out
}

/* ------------------------------------------------------------------ word lists */
// Generic words: anything that suggests the run is not real. Names: real names that must never ship.
const L = '\\p{L}\\p{N}_'
const word = (w: string) => new RegExp(`(?<![${L}])${w}(?![${L}])`, 'giu')
const prefix = (w: string) => new RegExp(`(?<![${L}])${w}`, 'giu')
const GENERIC: { label: string; re: RegExp }[] = [
  { label: 'prototyp', re: /prototyp/giu },
  { label: 'exempel', re: /exempel/giu },
  { label: 'demo', re: word('demo') },
  { label: 'kommer snart', re: /kommer\s+snart/giu },
  { label: 'placeholder', re: /placeholder/giu },
  { label: 'lorem', re: /lorem/giu },
  { label: 'TODO', re: word('todo') },
]
const NAMES: { label: string; re: RegExp }[] = [
  { label: 'Volt', re: word('volt') },
  { label: 'Wikells', re: prefix('wikells?') },
  ...['Bilia', 'Södertälje', 'Släpvagnen', 'Baggen', 'Karolinagården', 'Teoge'].map((n) => ({ label: n, re: prefix(n.toLowerCase()) })),
]
// Bracket placeholders like [NAMN], [PRIS], [DATUM], [Ange …]
const BRACKET = { label: '[PLATSHÅLLARE]', re: /\[(?:[A-ZÅÄÖ]{3,}(?:[ ._/-]?[A-ZÅÄÖ0-9]+)*|Ange[^\]]*)\]/gu }

type Mode = 'code' | 'text' | 'doc' | 'name'
/** Allowed technical uses that are never shown as text. */
function exempt(label: string, line: string, at: number, len: number, mode: Mode, where = ''): boolean {
  const before = line.slice(Math.max(0, at - 3), at)
  const after = line.slice(at + len, at + len + 3)
  if (mode === 'code') {
    // the JS/HTML identifier around the match
    let s = at, e = at + len
    while (s > 0 && /[A-Za-z0-9_$]/.test(line[s - 1])) s--
    while (e < line.length && /[A-Za-z0-9_$]/.test(line[e])) e++
    const tok = line.slice(s, e)
    if (tok.length > len && /[a-z][A-Z]|[A-Z]{2}[a-z]|^[A-Z][a-z]+[A-Z]/.test(tok)) return true          // camelCase identifier: getPrototypeOf, placeholderText
    if (label === 'prototyp' || label === 'placeholder') {
      if (/[A-Za-z0-9_$)\]]\.$/.test(line.slice(Math.max(0, s - 2), s)) || /^\.[A-Za-z_$]/.test(line.slice(e, e + 2))) return true // Object.prototype, x.placeholder
    }
  }
  // a forbidden-word list written as regexes (/a|b|c/ or [/a/i, /b/i]) in a self-check script, never shown
  if (mode === 'code' && (line.match(/\||\/[gimsuy]*,/g)?.length ?? 0) >= 4 && /(?:[|/(]|\\b)$/.test(line.slice(Math.max(0, at - 2), at)) && /^(?:[|/)]|\\b)/.test(line.slice(at + len))) return true
  if (label === '[PLATSHÅLLARE]' && mode === 'code' && !inString(line, at)) return true // array of constants: [EJLGH], [LEG_SM]
  // reference design copy (map §25): the list shows a missing client, address or date as `fact || '[KUND]'`; only these
  // three marks, only in the list's source and in the bundle built from it (minified `fact||`[KUND]``)
  if (label === '[PLATSHÅLLARE]' && mode === 'code' && /^(?:src\/screens\/ProjectList\.tsx|dist\/assets\/[^/]+\.js):/.test(where)
    && /\|\|\s?(['"`])\[(?:KUND|ADRESS|DATUM)\]\1$/.test(line.slice(Math.max(0, at - 4), at + len + 1))) return true
  if (label === 'placeholder' && mode === 'code' && !inString(line, at)) return true // identifier or prop name, never shown
  if (label === 'placeholder' && (mode === 'code')) {
    // attribute or property name: placeholder=, placeholder:, ::placeholder, "placeholder"
    if (/^\s*[=:?]/.test(after) || /::$/.test(before) || (/["'`]$/.test(before) && /^["'`]/.test(after))) return true
  }
  // the Integration dialog names the estimating program as an export target, as in the reference design
  if (label === 'Wikells' && mode !== 'doc' && (/^ Byggberäkningar/.test(line.slice(at + len, at + len + 16)) || /läsa in i $/.test(line.slice(Math.max(0, at - 10), at)))) return true
  // reference design copy: the "Exempeldata" pill on Koncernöversikt and the prompt's "Till exempel:"
  if (label === 'exempel' && mode === 'code' && (/^data[<"'`]/.test(line.slice(at + len, at + len + 5)) || /Till $/.test(line.slice(Math.max(0, at - 5), at)))) return true
  if (label === 'Volt' && mode === 'doc' && /\d\s*$/.test(line.slice(Math.max(0, at - 6), at))) return true // "230 volt", the unit
  return false
}

/** Rough: is position `at` inside a '…', "…" or `…` literal on this line? */
const inString = (line: string, at: number) => {
  let q: string | null = null
  for (let i = 0; i < at; i++) {
    const c = line[i]
    if (c === '\\') { i++; continue }
    if (q) { if (c === q) q = null } else if (c === "'" || c === '"' || c === '`') q = c
  }
  return q !== null
}
const inComment = (line: string, at: number) => {
  const t = line.trimStart()
  if (t.startsWith('//') || t.startsWith('/*') || t.startsWith('*')) return true
  const sl = line.lastIndexOf('//', at)
  if (sl >= 0 && line[sl - 1] !== ':') return true
  return line.lastIndexOf('/*', at) > line.lastIndexOf('*/', at)
}

/** Scan one line of text. code = source/dist; text = bundle strings; doc = document text layer; name = file names. */
function scanWords(text: string, where: string, mode: Mode) {
  const line = nfc(text)
  const lists = mode === 'doc' ? [...NAMES, BRACKET] : [...GENERIC, ...NAMES, BRACKET]
  for (const { label, re } of lists) {
    re.lastIndex = 0
    let m: RegExpExecArray | null
    while ((m = re.exec(line))) {
      if (!exempt(label, line, m.index, m[0].length, mode, where)) {
        const s = Math.max(0, m.index - 25)
        const note = mode === 'code' && inComment(line, m.index) ? ' (comment)' : ''
        err(note ? 'comments' : 'words', where, `"${label}"${note} in …${clip(line.slice(s, m.index + m[0].length + 25).replace(/\s+/g, ' '), 80)}…`)
        break
      }
    }
  }
  if (mode === 'doc') {
    // document text is verbatim; generic words there are reported but do not fail
    for (const { label, re } of GENERIC) {
      re.lastIndex = 0
      const m = re.exec(line)
      if (m) warn('words', where, `"${label}" in document text: …${clip(line.slice(Math.max(0, m.index - 25), m.index + 30), 70)}…`)
    }
  }
}

/* ------------------------------------------------------------------ deny-list */
interface DenyRule { full: RegExp; app: RegExp | null; tag: string; docs?: string[]; pages?: number[]; pid: ProjectId }
/** Python `re` pattern -> JS RegExp with Unicode-aware \w and \b, as Python 3 str patterns behave. */
function pyToJs(src: string): RegExp {
  let flags = 'gu'
  let p = src
  const inline = p.match(/^\(\?([aiLmsux]+)\)/)
  if (inline) { p = p.slice(inline[0].length); if (inline[1].includes('i')) flags += 'i'; if (inline[1].includes('s')) flags += 's'; if (inline[1].includes('m')) flags += 'm' }
  p = p.replace(/\(\?P<([A-Za-z_]\w*)>/g, '(?<$1>').replace(/\(\?P=([A-Za-z_]\w*)\)/g, '\\k<$1>')
  const W = '\\p{L}\\p{N}_'
  const B = `(?:(?<=[${W}])(?![${W}])|(?<![${W}])(?=[${W}]))`
  const SYNTAX = '^$\\.*+?()[]{}|/'
  let out = '', inClass = false
  for (let i = 0; i < p.length; i++) {
    const c = p[i]
    if (c === '\\' && i + 1 < p.length) {
      const n = p[++i]
      if (n === 'w') out += inClass ? W : `[${W}]`
      else if (n === 'W') out += inClass ? '\\W' : `[^${W}]`
      else if (n === 'b') out += inClass ? '\\x08' : B
      else if (n === 'B') out += inClass ? 'B' : `(?!${B})`
      else if (n === 'A') out += '^'
      else if (n === 'Z') out += '$'
      else if (/[A-Za-z0-9]/.test(n)) out += '\\' + n
      else if (SYNTAX.includes(n) || (inClass && n === '-')) out += '\\' + n
      else out += n
      continue
    }
    if (c === '[' && !inClass) inClass = true
    else if (c === ']' && inClass) inClass = false
    out += c
  }
  try { return new RegExp(out, flags) } catch {
    // engines without scoped modifiers: (?i:…) -> (?:…) with a global i flag (over-matches slightly, never under-matches)
    const scoped = /\(\?i:/.test(out)
    return new RegExp(out.replace(/\(\?[ims]+:/g, '(?:'), flags + (scoped && !flags.includes('i') ? 'i' : ''))
  }
}
/** Top-level alternatives of a Python pattern. */
function splitTop(src: string): string[] {
  const out: string[] = []
  let depth = 0, inClass = false, cur = ''
  for (let i = 0; i < src.length; i++) {
    const c = src[i]
    if (c === '\\') { cur += c + (src[i + 1] ?? ''); i++; continue }
    if (inClass) { if (c === ']') inClass = false; cur += c; continue }
    if (c === '[') inClass = true
    else if (c === '(') depth++
    else if (c === ')') depth--
    else if (c === '|' && depth === 0) { out.push(cur); cur = ''; continue }
    cur += c
  }
  out.push(cur)
  return out
}
/** Plain text with labels, links and ordinary words but no names. An alternative that matches it is layout cleanup
 * (URLs, "Org.nr:", "E-post" lines in documents), not a name, and is not applied to app code. */
const BENIGN = 'Org.nr: Orgnr Org nr E-post: E-POST Epost Email Tel: TEL Telefon Mobil Phone Fax https://www.example.se/a?b=1 www.estim.se ' +
  'info@example.se Kontaktperson Handläggare Uppdragsansvarig Beställare Datum: Sida 1 av 2 Ritad av Granskad av Hotell Mantel stambyte el och tele ' +
  'Postadress Besöksadress Box 123 Uppdragsnr 1234 Rev A 2026-12-07 Anbud Offert Kalkyl Timmar'
function appPattern(src: string): RegExp | null {
  const keep = splitTop(src).map((a) => a.replace(/^\^/, '').replace(/(?<!\\)\$$/, '')).filter((a) => {
    if (!a.trim() || /:\/\//.test(a)) return false
    try { const re = pyToJs(a); re.lastIndex = 0; if (re.test('')) return false; re.lastIndex = 0; return !re.test(BENIGN) } catch { return false }
  })
  return keep.length ? pyToJs(keep.join('|')) : null
}
let denyApp = 0
function loadDeny(): DenyRule[] {
  const rules: DenyRule[] = []
  for (const pid of IDS) {
    const f = join(PRIVATE, `redact.${pid}.json`)
    const d = readJson<{ rules: { match: string; docs?: string[]; pages?: number[] }[] }>(f)
    if (!d) { warn('deny', rel(f), 'deny-list file missing or unreadable, check skipped'); continue }
    d.rules.forEach((r, i) => {
      try {
        const scoped = !!(r.docs?.length || r.pages?.length)
        const app = scoped ? null : appPattern(r.match)
        if (app) denyApp++
        rules.push({ full: pyToJs(r.match), app, tag: `${pid}#${i}`, docs: r.docs, pages: r.pages, pid })
      } catch { warn('deny', `${pid}#${i}`, 'rule does not compile as a JS regex, skipped') }
    })
  }
  return rules
}
const DENY = loadDeny()
info.push(`deny-list: ${DENY.length} rules on document text, ${denyApp} name rules on app code, bundles, dist and file names`)
const denyHits = new Set<string>()
/**
 * Report "deny-list hit in <file>:<line>" without the matched text.
 * doc = text that came from the tender documents (lines, tables, drop-folder contents): every rule applies, scoped
 * rules only on their own doc/page. Otherwise (src, bundle, dist, file names) only the name part of unscoped rules.
 */
function scanDeny(text: string, where: string, opt: { doc?: boolean; scope?: { pid: ProjectId; doc: string; page: number } } = {}) {
  const t = nfc(text)
  for (const r of DENY) {
    let re: RegExp | null
    if (opt.doc || opt.scope) {
      if (r.docs?.length || r.pages?.length) {
        if (!opt.scope || opt.scope.pid !== r.pid) continue
        if (r.docs?.length && !r.docs.includes(opt.scope.doc)) continue
        if (r.pages?.length && !r.pages.includes(opt.scope.page)) continue
      }
      re = r.full
    } else re = r.app
    if (!re) continue
    re.lastIndex = 0
    if (re.test(t)) {
      const key = `${where}|${r.tag}`
      if (!denyHits.has(key)) { denyHits.add(key); err('deny', where, `deny-list hit in ${where} (rule ${r.tag})`) }
    }
  }
}

/* ------------------------------------------------------------------ kronor */
const KRONOR = /\d[\d\s.,]*\s?(?:kr|kronor|SEK|:-)(?![\p{L}\p{N}_])/iu
const kronorAllowed = (path: string) =>
  /^anbud\.sections\[[^\]]+\]\.quote\.(?:text|ref\.q)$/.test(path)

/* ------------------------------------------------------------------ bundle walk */
type Visit = (v: unknown, path: string) => void
function walk(v: unknown, path: string, visit: Visit) {
  visit(v, path)
  if (Array.isArray(v)) {
    v.forEach((x, i) => {
      const o = x as Record<string, unknown> | null
      const key = o && typeof o === 'object' && !Array.isArray(o) ? (o.nr ?? o.id ?? o.k ?? i) : i
      walk(x, `${path}[${String(key)}]`, visit)
    })
  } else if (v && typeof v === 'object') {
    for (const [k, x] of Object.entries(v)) walk(x, path ? `${path}.${k}` : k, visit)
  }
}
const isRef = (v: unknown): v is Ref =>
  !!v && typeof v === 'object' && !Array.isArray(v) && typeof (v as Ref).d === 'string' && typeof (v as Ref).p === 'number'

/* ------------------------------------------------------------------ per project */
const EXPECT: Record<ProjectId, { total?: number; tol?: number }> = {
  kolven: { total: 4334, tol: 2 },
  fageln: { total: 67.7, tol: 0.2 },
  ekorren: {},
}

const MASKED_DOCS: Record<ProjectId, (doc: string) => boolean> = {
  kolven: (d) => d.includes('42-4-1003'),
  fageln: (d) => d === 'mat' || d === 'besk',
  ekorren: () => false,
}

async function checkProject(pid: ProjectId) {
  const P = pid
  let b: ProjectBundle
  try {
    b = (await import(`../src/projects/${pid}/index.ts`)).default as ProjectBundle
  } catch (e) {
    err('load', P, `bundle does not load: ${(e as Error).message}`)
    return
  }
  if (!b || !Array.isArray(b.posts)) { err('load', P, 'bundle has no default export with posts'); return }
  const base = join(ROOT, 'public', 'b', pid)
  const mPath = join(base, 'manifest.json')
  const m = readJson<Manifest>(mPath)
  if (!m) err('docs', `${P} public/b/${pid}/manifest.json`, 'manifest missing or unreadable')

  // caches
  const linesCache = new Map<string, LinesFile | null>()
  const lines = (doc: string): LinesFile | null => {
    if (!linesCache.has(doc)) linesCache.set(doc, readJson<LinesFile>(join(base, 'lines', `${doc}.json`)))
    return linesCache.get(doc)!
  }
  const symCache = new Map<string, SymFile | null>()
  const sym = (doc: string): SymFile | null => {
    if (!symCache.has(doc)) {
      const f = m?.docs[doc]?.sym ? join(base, m.docs[doc].sym!) : join(base, 'sym', `${doc}.json`)
      symCache.set(doc, readJson<SymFile>(f))
    }
    return symCache.get(doc)!
  }
  const docOf = (id: string) => b.docs.find((d) => d.id === id)

  /* docs vs manifest and registry */
  const reg = readJson<{ docs: { id: string; pages: number | null }[] }>(join(ROOT, 'pipeline', 'projects', `${pid}.json`))
  if (!reg) err('docs', P, `pipeline/projects/${pid}.json missing`)
  const seenDoc = new Set<string>()
  for (const d of b.docs) {
    if (seenDoc.has(d.id)) err('docs', `${P} docs[${d.id}]`, 'duplicate doc id')
    seenDoc.add(d.id)
    const md = m?.docs[d.id]
    if (m && !md) { err('docs', `${P} docs[${d.id}]`, 'not in manifest.json'); continue }
    if (md && d.pages.length !== md.pages) err('docs', `${P} docs[${d.id}]`, `pages.length ${d.pages.length} ≠ manifest ${md.pages}`)
    if (md?.lines) {
      const l = lines(d.id)
      if (!l) err('docs', `${P} lines/${d.id}.json`, 'manifest says lines: true but the file is missing')
      else if (l.length !== md.pages) err('docs', `${P} lines/${d.id}.json`, `${l.length} pages of lines ≠ manifest ${md.pages}`)
    }
    if (md?.sym && !sym(d.id)) err('docs', `${P} ${md.sym}`, 'sym file in manifest is missing')
    if (d.view === 'deepzoom' && md && !md.dzi) err('docs', `${P} docs[${d.id}]`, 'view deepzoom but manifest has no dzi')
    if (md?.dzi && !existsSync(join(base, md.dzi))) err('docs', `${P} ${md.dzi}`, 'dzi file missing')
    if (d.view === 'table' && md && !md.table) err('docs', `${P} docs[${d.id}]`, 'view table but manifest has no table')
  }
  const missingReg = (reg?.docs ?? []).filter((rd) => !seenDoc.has(rd.id)).map((rd) => rd.id)
  if (missingReg.length > 8) err('docs', `${P} registry`, `${missingReg.length} of ${reg!.docs.length} registry docs are not in bundle docs: ${missingReg.slice(0, 6).join(', ')} …`)
  else for (const id of missingReg) err('docs', `${P} registry ${id}`, 'registry doc not in bundle docs')
  for (const f of b.files) if (f.doc && !docOf(f.doc)) err('docs', `${P} files[${f.name}]`, `doc "${f.doc}" not in docs`)

  /* refs (generic walk over the bundle and the sym legends) */
  const checkRef = (r: Ref, where: string) => {
    const d = docOf(r.d)
    if (!d) { err('refs', where, `doc "${r.d}" not in docs`); return }
    const n = m?.docs[r.d]?.pages ?? d.pages.length
    if (!Number.isInteger(r.p) || r.p < 1 || r.p > n) { err('refs', where, `${r.d} page ${r.p} out of range 1–${n}`); return }
    if (r.q != null) {
      const l = lines(r.d)
      if (!l) err('refs', where, `${r.d} s.${r.p}: quote given but no lines file ("${clip(r.q, 50)}")`)
      else if (!resolveQuote(l, r.p, r.q, r.line, r.endLine)) err('refs', where, `${r.d} s.${r.p}: quote does not resolve: "${clip(r.q, 60)}"`)
    }
    if (r.r) for (const rc of r.r) if (rc.length !== 4 || rc.some((x) => !(x >= 0 && x <= 100))) err('refs', where, `${r.d} s.${r.p}: rect out of 0–100: [${rc.join(', ')}]`)
    if (r.sym) {
      const s = sym(r.d)
      if (!s) err('refs', where, `${r.d}: sym codes given but no sym file`)
      else {
        const codes = new Set(s.legend.map((x) => x.code))
        for (const c of r.sym.codes) if (!codes.has(c)) err('refs', where, `${r.d}: sym code "${c}" not in legend`)
        if (r.sym.preset && !s.presets.some((x) => x.id === r.sym!.preset)) err('refs', where, `${r.d}: preset "${r.sym.preset}" not in sym presets`)
      }
    }
    if (!r.q && !r.r && !r.sym && !r.rows && d.view === 'page' && m?.docs[r.d]?.lines) warn('refs', where, `${r.d} s.${r.p}: page ref without quote (nothing highlights)`)
  }
  walk(b, '', (v, path) => { if (isRef(v)) checkRef(v, `${P} ${path}`) })
  for (const d of b.docs) {
    const s = m?.docs[d.id]?.sym ? sym(d.id) : null
    s?.legend.forEach((x) => { if (x.src) checkRef(x.src, `${P} sym/${d.id}.json legend[${x.code}].src`) })
  }

  /* symbol counts, qFrom */
  const symCounts: Record<string, Record<string, number>> = {}
  for (const [doc, md] of Object.entries(m?.docs ?? {})) {
    if (!md.sym) continue
    const s = sym(doc)
    if (!s) continue
    const c: Record<string, number> = {}
    for (const bx of s.boxes) {
      const code = s.legend[bx[4]]?.code
      if (!code) { err('qfrom', `${P} sym/${doc}.json`, `box with legend index ${bx[4]} out of range`); continue }
      c[code] = (c[code] ?? 0) + 1
    }
    symCounts[doc] = c
    for (const p of s.presets) if (p.rect.some((x) => !(x >= 0 && x <= 100))) err('qfrom', `${P} sym/${doc}.json preset ${p.id}`, 'rect out of 0–100')
  }
  for (const p of b.posts) {
    if (!p.qFrom) continue
    const where = `${P} post ${p.nr}`
    const c = symCounts[p.qFrom.doc]
    if (!c) { err('qfrom', where, `qFrom doc "${p.qFrom.doc}" has no sym file`); continue }
    const s = sym(p.qFrom.doc)!
    for (const code of p.qFrom.codes) if (!s.legend.some((x) => x.code === code)) err('qfrom', where, `qFrom code "${code}" not in ${p.qFrom.doc} legend`)
    const n = p.qFrom.codes.reduce((a, k) => a + (c[k] ?? 0), 0)
    if (n !== p.q) err('qfrom', where, `qFrom ${p.qFrom.doc} [${p.qFrom.codes.join(', ')}] = ${n} boxes ≠ post.q ${p.q}`)
  }

  /* posts and links */
  const nrs = new Set<string>()
  const secs = new Set(b.sections.map((s) => s.k))
  for (const p of b.posts) {
    const where = `${P} post ${p.nr}`
    if (nrs.has(p.nr)) err('posts', where, 'duplicate post nr')
    nrs.add(p.nr)
    if (!secs.has(p.sec)) err('posts', where, `section "${p.sec}" not in sections`)
    const hasRefs = (p.refs?.length ?? 0) > 0 || (p.qtyRefs?.length ?? 0) > 0
    if (!hasRefs && !(p.lvl === 'A' && p.basis)) err('posts', where, `no refs/qtyRefs and not lvl 'A' with a basis (lvl ${p.lvl})`)
    if (p.lvl === 'A' && !p.norm && !p.basis && !p.pctOf) warn('posts', where, "lvl 'A' without norm or basis")
    if (p.lvl === 'SM' && p.q != null) warn('posts', where, "lvl 'SM' but q is set")
    if (p.q == null && p.lvl !== 'SM' && !p.pctOf && !p.estimate && !p.qFrom && !p.formula) err('posts', where, `q is null but lvl is ${p.lvl}`)
    if (p.norm && p.add && Math.abs(p.norm.h + p.add.h - p.t) > 0.005) warn('posts', where, `norm ${p.norm.h} + add ${p.add.h} ≠ t ${p.t}`)
    for (const s of p.pctOf?.secs ?? []) if (!secs.has(s)) err('posts', where, `pctOf section "${s}" not in sections`)
  }
  for (const p of b.posts) for (const n of p.pctOf?.posts ?? []) if (!nrs.has(n)) err('posts', `${P} post ${p.nr}`, `pctOf post "${n}" does not exist`)
  const linkCheck = (kind: string, id: string, posts: string[] | undefined) => {
    for (const n of posts ?? []) if (!nrs.has(n)) err('posts', `${P} ${kind} ${id}`, `links post "${n}" that does not exist`)
  }
  b.flags.forEach((x) => linkCheck('flag', x.id, x.posts))
  b.krav.forEach((x) => linkCheck('krav', x.id, x.posts))
  b.checklist.forEach((x) => linkCheck('check', x.id, x.posts))
  b.products.forEach((x) => linkCheck('product', x.id, x.posts))
  b.tables.forEach((t) => t.rows.forEach((r) => linkCheck(`table ${t.id} row`, r.id, r.posts)))

  /* totals */
  try {
    const st = { overrides: {}, settings: {}, reviewed: {}, pageReviewed: {}, accepted: {}, anbud: {}, checklist: {} }
    const c = computeCalc(b, st, symCounts)
    const e = EXPECT[pid]
    const line = `${P}: total ${c.total.toFixed(1)} h · B+R ${c.stated.toFixed(1)} h · outside ${c.outside.toFixed(1)} h · ${c.weeks} v at ${c.mont} mont · ${b.posts.length} posts in ${b.sections.length} sections`
    info.push(line)
    if (e.total != null && Math.abs(c.total - e.total) > (e.tol ?? 0)) err('totals', P, `total ${c.total.toFixed(1)} h, expected ${e.total} ± ${e.tol}`)
    if (!Number.isFinite(c.total)) err('totals', P, 'total is not a finite number')
  } catch (e) {
    err('totals', P, `computeCalc threw: ${(e as Error).message}`)
  }

  /* bundle text: forbidden words, deny-list, kronor */
  walk(b, '', (v, path) => {
    if (typeof v !== 'string') return
    const where = `${P} bundle ${path}`
    scanWords(v, where, 'text')
    scanDeny(v, where)
    if (KRONOR.test(nfc(v)) && !kronorAllowed(path)) err('kronor', where, `kronor outside a quoted AF term: "${clip(v, 70)}"`)
  })

  /* document text layers and tables */
  for (const d of b.docs) {
    const l = lines(d.id)
    if (l) {
      l.forEach((page, pi) => page.forEach((ln) => {
        const where = `public/b/${pid}/lines/${d.id}.json s.${pi + 1}`
        scanWords(ln[4], where, 'doc')
        scanDeny(ln[4], where, { scope: { pid, doc: d.id, page: pi + 1 } })
      }))
      if (MASKED_DOCS[pid](d.id)) l.forEach((page, pi) => {
        const txt = page.map((x) => x[4]).join('\n')
        if (KRONOR.test(nfc(txt))) err('kronor', `public/b/${pid}/lines/${d.id}.json s.${pi + 1}`, 'kronor on a page that must be masked')
      })
    }
    const tf = m?.docs[d.id]?.table
    if (tf) {
      const raw = existsSync(join(base, tf)) ? readFileSync(join(base, tf), 'utf8') : null
      if (!raw) err('docs', `${P} ${tf}`, 'table file in manifest is missing')
      else scanFileText(raw, `public/b/${pid}/${tf}`, 'doc')
    }
  }
  for (const f of walkFiles(join(base, 'sym'))) scanFileText(readFileSync(f, 'utf8'), rel(f), 'doc')

  /* drop folder */
  const dropDir = join(DROP, b.meta.name)
  if (existsSync(dropDir)) {
    const disk = new Set(walkFiles(dropDir).map((f) => nfc(relative(dropDir, f))))
    const want = new Set(b.files.map((f) => nfc(f.folder ? `${f.folder}/${f.name}` : f.name)))
    for (const w of want) if (!disk.has(w)) err('files', `${P} files[]`, `"${w}" is not in the drop folder`)
    for (const dsk of disk) if (!want.has(dsk)) err('files', `${P} drop folder`, `"${dsk}" is on disk but not in files[]`)
    for (const f of walkFiles(dropDir)) {
      const r = rel(f)
      scanWords(relative(dropDir, f), `drop folder name ${r}`, 'name')
      scanDeny(relative(dropDir, f), `drop folder name ${r}`)
      scanDropContent(f)
    }
    info.push(`${P}: drop folder ${rel(dropDir)} has ${disk.size} files, files[] has ${want.size}`)
  } else {
    warn('files', P, `drop folder ${rel(dropDir)} not found, files[] not compared`)
  }
}

/** Contents of a drop-folder file: names and deny-list (document text, generic words not checked). */
function scanDropContent(f: string) {
  const ext = extname(f).toLowerCase()
  let text = ''
  if (ext === '.pdf') {
    const r = spawnSync('pdftotext', ['-q', '-enc', 'UTF-8', f, '-'], { encoding: 'utf8', maxBuffer: 64 << 20 })
    if (r.error) { warn('deny', rel(f), 'pdftotext not available, content not scanned'); return }
    text = r.stdout ?? ''
  } else if (ext === '.xlsx' || ext === '.docx') {
    const r = spawnSync('unzip', ['-p', f], { encoding: 'utf8', maxBuffer: 64 << 20 })
    text = (r.stdout ?? '').replace(/<[^>]+>/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
  } else return
  text.split(/\n/).forEach((ln, i) => {
    if (!ln.trim()) return
    const where = `${rel(f)}:${i + 1}`
    for (const { label, re } of NAMES) { re.lastIndex = 0; const m = re.exec(nfc(ln)); if (m && !exempt(label, nfc(ln), m.index, m[0].length, 'doc')) err('words', where, `"${label}" in file content`) }
    scanDeny(ln, where, { doc: true })
  })
}

/** Scan a text file line by line (long minified lines are split for readable locations). */
function scanFileText(raw: string, where: string, mode: Mode) {
  raw.split('\n').forEach((ln, i) => {
    if (ln.length > 4000) {
      for (let k = 0; k < ln.length; k += 4000) {
        const chunk = ln.slice(Math.max(0, k - 40), k + 4000)
        scanWords(chunk, `${where}:${i + 1}:${k + 1}`, mode)
        scanDeny(chunk, `${where}:${i + 1}`, { doc: mode === 'doc' })
      }
    } else {
      scanWords(ln, `${where}:${i + 1}`, mode)
      scanDeny(ln, `${where}:${i + 1}`, { doc: mode === 'doc' })
    }
  })
}

/* ------------------------------------------------------------------ src and dist */
function checkSources() {
  const TEXT = new Set(['.ts', '.tsx', '.json', '.css'])
  for (const f of walkFiles(join(ROOT, 'src'))) {
    if (!TEXT.has(extname(f))) continue
    if (/\.(test|spec)\.tsx?$/.test(f) || f.includes('__tests__')) continue // unit tests are not shipped
    scanFileText(readFileSync(f, 'utf8'), rel(f), 'code')
  }
  const dist = join(ROOT, 'dist')
  if (existsSync(dist)) {
    const DT = new Set(['.html', '.js', '.css', '.json', '.svg', '.txt', '.webmanifest', '.xml'])
    let n = 0
    for (const f of walkFiles(dist)) {
      if (!DT.has(extname(f))) continue
      const r = relative(dist, f)
      const isDocText = /^b\/[^/]+\/(lines|tables|sym)\//.test(r)
      let raw = readFileSync(f, 'utf8')
      // library code (exceljs, core-js) uses the English word "prototype" in strings and module names; never shown
      if (extname(f) === '.js') raw = raw.replace(/(?<![A-Za-z])prototype(?![A-Za-z])/g, 'PROTO')
      if (extname(f) === '.svg') raw = raw.replace(/<(style|script)[\s\S]*?<\/\1>/g, '').replace(/<[^>]*>/g, '\n') // only text nodes are visible; path data is not text
      scanFileText(raw, rel(f), isDocText ? 'doc' : 'code')
      n++
    }
    info.push(`dist: ${n} text files scanned`)
  } else info.push('dist: not present, skipped')
}

/* ------------------------------------------------------------------ self-test (bun scripts/validate.ts --selftest) */
function selftest(): never {
  const cases: [string, Mode, boolean, string?][] = [
    ["label: 'Ange namn [NAMN]'", 'code', true],
    ['<span>Det här är en prototyp</span>', 'code', true],
    ["const t = 'Offert från Volt'", 'code', true],
    ["title: 'Kommer snart'", 'text', true],
    ['Visa demo', 'text', true],
    ['estim-demo', 'code', true],
    ["placeholder=\"Exempel: 12\"", 'code', true],
    ["<input placeholder={ph} />", 'code', false],
    ['const p = Object.getPrototypeOf(x); y.prototype.z', 'code', false],
    ['const re = /[A-Z]{1,2}-\\d/', 'code', false],
    ['for (const w of [/prototyp/i, /exempel/i, /volt/i, /bilia/i, /teoge/i, /todo/i])', 'code', false],
    ['refs: [EJLGH], q: [LEG_SM]', 'code', false],
    ["label: 'Kontakt [NAMN]'", 'code', true],
    ["title: 'Volt Vision'", 'code', true],
    ['Matning 400 Volt till laddbox', 'doc', false],
    ['Fotodokumentation av befintligt', 'text', false],
    ['Sektionsdata El · 4.010 WC/Dusch', 'text', false],
    ["{b.meta.place || '[ADRESS]'}", 'code', false, 'src/screens/ProjectList.tsx:102'],
    ['children:t.meta.client||`[KUND]`', 'code', false, 'dist/assets/index-x.js:10:1'],
    ["{b.meta.place || '[ADRESS]'}", 'code', true, 'src/screens/Home.tsx:40'],
    ["{p.contact || '[NAMN]'}", 'code', true, 'src/screens/ProjectList.tsx:90'],
    ["{p.date || '[DATUM] saknas'}", 'code', true, 'src/screens/ProjectList.tsx:91'],
    ["{b.meta.client ?? '[KUND]'}", 'code', true, 'src/screens/ProjectList.tsx:92'],
    ['sub="Moment, timmar och priser. Går att läsa in i Wikells."', 'code', false],
    ["const s = 'Kalkyl från Wikells'", 'code', true],
  ]
  let bad = 0
  for (const [txt, mode, want, where = 'selftest'] of cases) {
    const before = errors.length
    scanWords(txt, where, mode)
    const got = errors.length > before
    errors.length = before
    if (got !== want) { bad++; console.log(`selftest FAIL: ${JSON.stringify(txt)} (${mode}) expected ${want ? 'hit' : 'clean'}`) }
  }
  const k: [string, boolean][] = [['500 000 kronor', true], ['25 000 kr', true], ['1 200:-', true], ['12 krav', false], ['E-BSK s. 13', false], ['144 450 kr inkl. moms', true]]
  for (const [txt, want] of k) if (KRONOR.test(txt) !== want) { bad++; console.log(`selftest FAIL kronor: ${txt}`) }
  console.log(bad ? `selftest: ${bad} failing` : 'selftest: ok')
  process.exit(bad ? 1 : 0)
}
if (process.argv.includes('--selftest')) selftest()

/* ------------------------------------------------------------------ main */
for (const pid of IDS) await checkProject(pid)
checkSources()

const byGroup = (list: typeof errors) => GROUPS.map((g) => [g, list.filter((e) => e.g === g)] as const).filter(([, l]) => l.length)
console.log('\nestim validate\n')
for (const l of info) console.log('  ' + l)
const MAX = Number(process.env.VALIDATE_MAX ?? 40)
for (const [g, list] of byGroup(warnings)) {
  console.log(`\nwarn ${g} (${list.length})`)
  for (const e of list.slice(0, MAX)) console.log(`  - ${e.where}: ${e.msg}`)
  if (list.length > MAX) console.log(`  … ${list.length - MAX} more (VALIDATE_MAX=${list.length} to see all)`)
}
for (const [g, list] of byGroup(errors)) {
  console.log(`\nFAIL ${g} (${list.length})`)
  for (const e of list.slice(0, MAX)) console.log(`  - ${e.where}: ${e.msg}`)
  if (list.length > MAX) console.log(`  … ${list.length - MAX} more (VALIDATE_MAX=${list.length} to see all)`)
}
const summary = GROUPS.map((g) => `${g} ${errors.filter((e) => e.g === g).length}`).join(' · ')
console.log(`\n${errors.length ? 'FAIL' : 'OK'}: ${errors.length} errors, ${warnings.length} warnings  (${summary})\n`)
process.exit(errors.length ? 1 : 0)
