// Swedish number and date formatting. No-break space (U+00A0) as thousands separator, like sv-SE toLocaleString.
const NB = '\u00a0'
export function fmtNum(n: number, dec = 0): string {
  const s = Math.abs(n).toFixed(dec)
  const [i, d] = s.split('.')
  const int = i.replace(/\B(?=(\d{3})+(?!\d))/g, NB)
  return (n < 0 ? '−' : '') + int + (d ? ',' + d : '')
}
/** Hours: whole hours above 100, one decimal below, trailing ",0" dropped. */
export function fmtH(n: number): string {
  if (Math.abs(n) >= 100) return fmtNum(Math.round(n))
  const r = Math.round(n * 10) / 10
  return Number.isInteger(r) ? fmtNum(r) : fmtNum(r, 1)
}
/** Unit time: up to two decimals, e.g. 0,55 · 10,28 · 4 */
/** Norm time per unit: up to 2 decimals, 3 below 0,1 h (cable runs like 0,045 h/m). */
export function fmtT(n: number): string {
  const dp = Math.abs(n) < 0.1 ? 3 : 2
  const r = Math.round(n * 10 ** dp) / 10 ** dp
  if (Number.isInteger(r)) return fmtNum(r)
  for (let d = 1; d < dp; d++) if (Math.round(r * 10 ** d) / 10 ** d === r) return fmtNum(r, d)
  return fmtNum(r, dp)
}
export function fmtRange(lo: number, hi: number): string {
  const s = (v: number) => (v > 0 ? '+' : v < 0 ? '−' : '') + fmtNum(Math.abs(Math.round(v)))
  return lo === hi ? `${s(lo)} h` : `${s(lo)}–${fmtNum(Math.abs(Math.round(hi)))} h`
}
const MON = ['jan', 'feb', 'mar', 'apr', 'maj', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec']
export function fmtDate(iso: string, withYear = true): string {
  const d = new Date(iso + (iso.length === 10 ? 'T12:00:00' : ''))
  if (!iso || isNaN(d.getTime())) return '–' // the documents give no date
  return `${d.getDate()} ${MON[d.getMonth()]}` + (withYear ? ` ${d.getFullYear()}` : '')
}
/** "idag", "imorgon", "om 14 dagar", "för 3 dagar sedan" relative to now. */
export function fmtRel(iso: string, now = new Date()): string {
  const a = new Date(iso + (iso.length === 10 ? 'T12:00:00' : ''))
  const day = (x: Date) => Math.floor(new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime() / 864e5)
  const diff = day(a) - day(now)
  if (diff === 0) return 'idag'
  if (diff === 1) return 'imorgon'
  if (diff === -1) return 'igår'
  return diff > 0 ? `om ${diff} dagar` : `för ${-diff} dagar sedan`
}
export const plural = (n: number, one: string, many: string) => `${fmtNum(n)} ${n === 1 ? one : many}`
const DASHES = '‐‑‒–—―−'
/** A name as a keyboard types it: any dash as -, and the spaces between words as one (NFKC makes a no-break space a space). */
const typable = (s: string) => [...s.normalize('NFKC')].map((c) => (DASHES.includes(c) ? '-' : c)).join('').split(' ').filter(Boolean).join(' ')
/** Whether what was typed is the name; case counts, so a careless guess does not pass. */
export const sameName = (typed: string, name: string) => typable(name) !== '' && typable(typed) === typable(name)
