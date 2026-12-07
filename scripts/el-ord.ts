/**
 * El-ord i andra discipliners handlingar. Reads public/b/<id>/lines/<doc>.json for every doc that is
 * not an el document and writes src/projects/<id>/gen/el-ord.json: { [doc]: { [page]: words[] } }.
 * Run: bun scripts/el-ord.ts [--print]
 */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { EL_GROUPS } from '../src/viewers/status'

const ROOT = join(import.meta.dir, '..')
const IDS = ['kolven', 'ekorren', 'fageln'] as const
const L = '[a-zåäöéü]'
/** The words from the review: matning, anslutning, uttag, elvärme, styr, larm. Compounds count ("eluttag", "brandlarm"). */
const WORDS: [string, RegExp][] = [
  ['matning', new RegExp(`matning${L}*`, 'iu')],
  ['anslutning', new RegExp(`anslutning${L}*`, 'iu')],
  ['uttag', new RegExp(`uttag(?!n)${L}*`, 'iu')],
  ['elvärme', new RegExp(`elvärme${L}*`, 'iu')],
  ['styr', new RegExp(`(?<!${L})styr(?:s|d|t|da|ning${L}*|system${L}*|skåp${L}*|utrustning${L}*|enhet${L}*|kort${L}*|automatik${L}*)?(?!${L})`, 'iu')],
  ['larm', new RegExp(`larm(?!${L}*\\s*nummer)${L}*`, 'iu')],
]

const print = process.argv.includes('--print')
for (const id of IDS) {
  const b = (await import(join(ROOT, 'src/projects', id, 'index.ts'))).default
  const out: Record<string, Record<number, string[]>> = {}
  for (const d of b.docs) {
    if (EL_GROUPS.includes(d.group)) continue
    const f = join(ROOT, 'public/b', id, 'lines', `${d.id}.json`)
    if (!existsSync(f)) continue
    const pages: [number, number, number, number, string][][] = JSON.parse(readFileSync(f, 'utf8'))
    pages.forEach((lines, i) => {
      const text = lines.map((l) => l[4]).join(' ')
      const hit = WORDS.filter(([, re]) => re.test(text)).map(([w]) => w)
      if (!hit.length) return
      ;(out[d.id] ??= {})[i + 1] = hit
      if (print) {
        const ex = WORDS.filter(([w]) => hit.includes(w)).map(([w, re]) => `${w}: "${text.match(re)![0]}"`).join(', ')
        console.log(`  ${id} ${d.short} s.${i + 1} (${d.group}${d.relevant ? '' : ', ej relevant'}) ${ex}`)
      }
    })
  }
  const dir = join(ROOT, 'src/projects', id, 'gen')
  mkdirSync(dir, { recursive: true })
  writeFileSync(join(dir, 'el-ord.json'), JSON.stringify(out) + '\n')
  const n = Object.values(out).reduce((a, p) => a + Object.keys(p).length, 0)
  console.log(`${id}: ${n} sidor med el-ord i ${Object.keys(out).length} dokument`)
}
