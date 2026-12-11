// Owner: U2. "Krav mot kalkylen": krav about counts or exclusions checked against the calc's quantities
// (Main.dc.html kmot 2228–2284). Pure, so it can be tested and shared by Kravkontroll and Översikt.
import type { Krav, Post, ProjectBundle, Ref } from '../../../types/bundle'
import type { CalcResult } from '../../../types/calc'

export interface KmotRow {
  ok: boolean
  kind: 'Antal' | 'Ska inte rivas' | 'Ingår inte'
  krav: string
  kravId: string
  ref: Ref | null
  nr: string
  post: string
  exp: string
  got: string
  msg: string
}
export interface Kmot { rows: KmotRow[]; nOk: number; nDev: number; title: string; sub: string }

const BASE: [RegExp, string, string][] = [[/badrum/i, 'bad', 'badrum'], [/sovrum/i, 'sov', 'sovrum och halvrum'], [/\bwc\b/i, 'wc', 'WC'], [/kök/i, 'kok', 'kök'], [/lägenhet/i, 'lgh', 'lägenheter']]
const ITEMS = [/golvvärme/i, /handdukstork/i, /mätar/i, /brandvarnare/i, /termostat/i, /spegelskåp/i]
const ALL = /(?<![\p{L}])(samtliga|varje|alla)(?![\p{L}])/iu
const NEG = /(skall|ska) (ej|inte) (rivas|demonteras|utföras|ingå)|ingår (ej|inte)/i
const GEN = /^(system|anläggning|anläggningar|installation|installationer|följande|delar|befintlig|befintliga)$/i
const KL: Record<string, string> = { lgh: 'lgh', sov: 'sovrum och halvrum', bv: 'brandvarnare', kok: 'kök', bad: 'badrum', wc: 'WC' }

const fq = (x: number) => x.toLocaleString('sv-SE')
const short = (t: string) => (t.length > 150 ? t.slice(0, 147).replace(/\s+\S*$/, '') + '…' : t)
const sn = (x: string) => (x.length > 64 ? x.slice(0, 61).replace(/\s+\S*$/, '') + '…' : x)

/** Which count a post's quantity is a whole multiple of (types and flats only), as in the reference design. */
export function derivedFrom(p: Post, q: number | null, counts: Record<string, number>): string | null {
  if (q == null || !(+p.sec <= 4 || p.unit === 'lgh')) return null
  for (const k of Object.keys(KL)) {
    const base = counts[k]
    if (!base) continue
    for (let m = 1; m <= 6; m++) if (q === base * m) return k
  }
  return null
}

export function kravMotKalkyl(b: ProjectBundle, calc: CalcResult): Kmot {
  const out: Kmot = { rows: [], nOk: 0, nDev: 0, title: '', sub: '' }
  const counts = b.counts
  if (!counts || !b.krav.length) return out
  const qOf = (p: Post) => calc.posts[p.nr]?.q ?? null
  const posts = b.posts.filter((p) => !p.outside && p.unit !== '%')
  const byNr = new Map(posts.map((p) => [p.nr, p]))
  const seen = new Set<string>()
  b.krav.forEach((k: Krav, i) => {
    const t = k.text
    const ref = k.refs[0] ?? null
    if (ALL.test(t)) {
      const base = BASE.find((x) => x[0].test(t))
      if (base && counts[base[1]]) {
        const it = ITEMS.find((re) => re.test(t))
        let ps = (k.posts ?? []).map((nr) => byNr.get(nr)).filter(Boolean) as Post[]
        if (!ps.length && it) ps = posts.filter((p) => it.test(p.name))
        // Our krav are short summaries, not raw document lines: compare only when the post counts the same thing
        // (same room count) or names the item. "wc/dusch ... infällda" against the kitchen count is not a count claim.
        ps = ps.filter((p) => qOf(p) != null && (derivedFrom(p, qOf(p), counts) === base[1] || (it && it.test(p.name))))
        for (const p of ps) {
          const key = p.nr + '|' + base[1]
          if (seen.has(key)) continue
          seen.add(key)
          const n = counts[base[1]], q = qOf(p)!
          const drv = derivedFrom(p, q, counts)
          const perOther = drv && drv !== base[1] && counts[drv] ? drv : null
          const ok = q >= n
          out.rows.push({
            ok, kind: 'Antal', krav: short(t), kravId: k.id, ref, nr: p.nr, post: sn(p.name),
            exp: `${n} ${base[2]}`, got: `${fq(q)} ${p.unit}${perOther ? ` (räknat per ${KL[perOther]})` : ''}`,
            msg: ok ? 'Kalkylen täcker leveranskravet' : `Kalkylen har ${fq(n - q)} färre än leveranskravet anger`,
          })
        }
      }
    }
    // an option is priced on its own line, not an exclusion
    if (NEG.test(t) && !/^option/i.test(t)) {
      const riv = /rivas|demonteras/i.test(t)
      const tail = (t.split(':')[1] || '').replace(/[.,]/g, ' ')
      const objs = tail.split(/\s+/).filter((w) => w.length >= 5 && !GEN.test(w)).slice(0, 4)
      if (!objs.length) return
      const hits = posts.filter((p) => qOf(p) && objs.some((w) => p.name.toLowerCase().includes(w.toLowerCase().slice(0, 6))) && (!riv || /riv|demont/i.test(p.name)))
      const key = 'neg|' + i
      if (seen.has(key)) return
      seen.add(key)
      out.rows.push({
        ok: !hits.length, kind: riv ? 'Ska inte rivas' : 'Ingår inte', krav: short(t), kravId: k.id, ref,
        nr: hits[0]?.nr ?? '', post: hits.length ? sn(hits[0].name) : 'Ingen post',
        exp: 'Inget i kalkylen', got: hits.length ? (hits.length === 1 ? '1 post' : `${hits.length} poster`) : 'Inget i kalkylen',
        msg: hits.length ? 'Kalkylen har med något leveranskravet utesluter' : `Ingen post ${riv ? 'river' : 'tar med'} ${objs.join(', ').toLowerCase()}`,
      })
    }
  })
  out.rows.sort((a, c) => (a.ok === c.ok ? 0 : a.ok ? 1 : -1))
  out.nOk = out.rows.filter((r) => r.ok).length
  out.nDev = out.rows.length - out.nOk
  out.title = out.nDev ? `${out.nDev} leveranskrav avviker från kalkylen` : `Alla ${out.rows.length} kontroller stämmer`
  out.sub = `${out.rows.length} leveranskrav om antal och omfattning jämförda med kalkylens mängder`
  return out
}
