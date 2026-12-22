/**
 * Forbidden words and names in the app: its sources (src, without the unit tests) and, when there is one, the build
 * (dist). Run: bun run validate
 * Exits 1 when any is found, also in a comment.
 */
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { extname, join, relative } from 'node:path'

const ROOT = join(import.meta.dirname, '..')
const errors: string[] = []
const clip = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + '…' : s)

function walkFiles(dir: string): string[] {
  return readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((f) => f.isFile() && !f.name.startsWith('.')).map((f) => join(f.parentPath, f.name))
}

/* ------------------------------------------------------------------ word lists */
// Generic words: anything that suggests the run is not real. Names: real names that must never ship.
const L = '\\p{L}\\p{N}_'
const word = (w: string) => new RegExp(`(?<![${L}])${w}(?![${L}])`, 'giu')
const prefix = (w: string) => new RegExp(`(?<![${L}])${w}`, 'giu')
const FORBIDDEN: { label: string; re: RegExp }[] = [
  { label: 'prototyp', re: /prototyp/giu },
  { label: 'exempel', re: /exempel/giu },
  { label: 'demo', re: word('demo') },
  { label: 'kommer snart', re: /kommer\s+snart/giu },
  { label: 'placeholder', re: /placeholder/giu },
  { label: 'lorem', re: /lorem/giu },
  { label: 'TODO', re: word('todo') },
  { label: 'Volt', re: word('volt') },
  { label: 'Wikells', re: prefix('wikells?') },
  ...['Bilia', 'Södertälje', 'Släpvagnen', 'Baggen', 'Karolinagården', 'Teoge'].map((n) => ({ label: n, re: prefix(n.toLowerCase()) })),
  // bracket placeholders like [NAMN], [PRIS], [DATUM], [Ange …]
  { label: '[PLATSHÅLLARE]', re: /\[(?:[A-ZÅÄÖ]{3,}(?:[ ._/-]?[A-ZÅÄÖ0-9]+)*|Ange[^\]]*)\]/gu },
]

/** Allowed technical uses that are never shown as text. */
function exempt(label: string, line: string, at: number, len: number, where: string): boolean {
  const before = line.slice(Math.max(0, at - 3), at)
  const after = line.slice(at + len, at + len + 3)
  // the JS/HTML identifier around the match
  let s = at, e = at + len
  while (s > 0 && /[A-Za-z0-9_$]/.test(line[s - 1])) s--
  while (e < line.length && /[A-Za-z0-9_$]/.test(line[e])) e++
  const tok = line.slice(s, e)
  if (tok.length > len && /[a-z][A-Z]|[A-Z]{2}[a-z]|^[A-Z][a-z]+[A-Z]/.test(tok)) return true // camelCase identifier: getPrototypeOf, placeholderText
  if (label === 'prototyp' || label === 'placeholder') {
    if (/[A-Za-z0-9_$)\]]\.$/.test(line.slice(Math.max(0, s - 2), s)) || /^\.[A-Za-z_$]/.test(line.slice(e, e + 2))) return true // Object.prototype, x.placeholder
  }
  if (label === '[PLATSHÅLLARE]') {
    if (!inString(line, at)) return true // array of constants: [EJLGH], [LEG_SM]
    // reference design copy (map §25): the list shows a missing client, address or date as `fact || '[KUND]'`; only these
    // three marks, only in the list's source and in the bundle built from it (minified `fact||`[KUND]``)
    if (/^(?:src\/screens\/ProjectList\.tsx|dist\/assets\/[^/]+\.js):/.test(where)
      && /\|\|\s?(['"`])\[(?:KUND|ADRESS|DATUM)\]\1$/.test(line.slice(Math.max(0, at - 4), at + len + 1))) return true
  }
  if (label === 'placeholder') {
    // identifier, attribute or property name, never shown: placeholder=, placeholder:, ::placeholder, "placeholder"
    if (!inString(line, at) || /^\s*[=:?]/.test(after) || /::$/.test(before) || (/["'`]$/.test(before) && /^["'`]/.test(after))) return true
  }
  // the Integration dialog names the estimating program as an export target, as in the reference design
  return label === 'Wikells' && (/^ Byggberäkningar/.test(line.slice(at + len, at + len + 16)) || /läsa in i $/.test(line.slice(Math.max(0, at - 10), at)))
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

/** The first hit of each forbidden word on a line. */
function scan(text: string, where: string): string[] {
  const line = text.normalize('NFC')
  return FORBIDDEN.flatMap(({ label, re }) => {
    const m = [...line.matchAll(re)].find((x) => !exempt(label, line, x.index, x[0].length, where))
    return m ? [`${where}: "${label}" in …${clip(line.slice(Math.max(0, m.index - 25), m.index + m[0].length + 25).replace(/\s+/g, ' '), 80)}…`] : []
  })
}

/** Scan a text file line by line (long minified lines are split for readable locations). */
function scanFile(raw: string, where: string) {
  raw.split('\n').forEach((ln, i) => {
    if (ln.length <= 4000) return errors.push(...scan(ln, `${where}:${i + 1}`))
    for (let k = 0; k < ln.length; k += 4000) errors.push(...scan(ln.slice(Math.max(0, k - 40), k + 4000), `${where}:${i + 1}:${k + 1}`))
  })
}

/* ------------------------------------------------------------------ self-test (bun scripts/validate.ts --selftest) */
if (process.argv.includes('--selftest')) {
  const cases: [string, boolean, string?][] = [
    ["label: 'Ange namn [NAMN]'", true],
    ['<span>Det här är en prototyp</span>', true],
    ["const t = 'Offert från Volt'", true],
    ["title: 'Kommer snart'", true],
    ['Visa demo', true],
    ['estim-demo', true],
    ["placeholder=\"Exempel: 12\"", true],
    ["<input placeholder={ph} />", false],
    ['const p = Object.getPrototypeOf(x); y.prototype.z', false],
    ['const re = /[A-Z]{1,2}-\\d/', false],
    ['refs: [EJLGH], q: [LEG_SM]', false],
    ["label: 'Kontakt [NAMN]'", true],
    ["title: 'Volt Vision'", true],
    ['Fotodokumentation av befintligt', false],
    ['Sektionsdata El · 4.010 WC/Dusch', false],
    ["{b.meta.place || '[ADRESS]'}", false, 'src/screens/ProjectList.tsx:102'],
    ['children:t.meta.client||`[KUND]`', false, 'dist/assets/index-x.js:10:1'],
    ["{b.meta.place || '[ADRESS]'}", true, 'src/screens/Home.tsx:40'],
    ["{p.contact || '[NAMN]'}", true, 'src/screens/ProjectList.tsx:90'],
    ["{p.date || '[DATUM] saknas'}", true, 'src/screens/ProjectList.tsx:91'],
    ["{b.meta.client ?? '[KUND]'}", true, 'src/screens/ProjectList.tsx:92'],
    ['sub="Moment, timmar och priser. Går att läsa in i Wikells."', false],
    ["const s = 'Kalkyl från Wikells'", true],
  ]
  const bad = cases.filter(([text, want, where = 'selftest']) => scan(text, where).length > 0 !== want)
  for (const [text, want] of bad) console.log(`selftest FAIL: ${JSON.stringify(text)} expected ${want ? 'hit' : 'clean'}`)
  console.log(bad.length ? `selftest: ${bad.length} failing` : 'selftest: ok')
  process.exit(bad.length ? 1 : 0)
}

/* ------------------------------------------------------------------ main */
const src = walkFiles(join(ROOT, 'src')).filter((f) => ['.ts', '.tsx', '.json', '.css'].includes(extname(f)) && !/\.(test|spec)\.tsx?$/.test(f))
for (const f of src) scanFile(readFileSync(f, 'utf8'), relative(ROOT, f))
const dist = join(ROOT, 'dist')
const built = existsSync(dist) ? walkFiles(dist).filter((f) => ['.html', '.js', '.css', '.json', '.svg', '.txt', '.webmanifest', '.xml'].includes(extname(f))) : []
for (const f of built) {
  let raw = readFileSync(f, 'utf8')
  // library code (exceljs, core-js) uses the English word "prototype" in strings and module names; never shown
  if (extname(f) === '.js') raw = raw.replace(/(?<![A-Za-z])prototype(?![A-Za-z])/g, 'PROTO')
  if (extname(f) === '.svg') raw = raw.replace(/<(style|script)[\s\S]*?<\/\1>/g, '').replace(/<[^>]*>/g, '\n') // only text nodes are visible; path data is not text
  scanFile(raw, relative(ROOT, f))
}
for (const e of errors) console.log(`  - ${e}`)
console.log(`validate ${errors.length ? 'FAIL' : 'OK'}: ${errors.length} forbidden words in ${src.length} source files and ${built.length} built files${built.length ? '' : ' (no dist)'}`)
process.exit(errors.length ? 1 : 0)
