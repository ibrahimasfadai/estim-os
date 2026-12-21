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
const MON = ['jan', 'feb', 'mar', 'apr', 'maj', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec']
export function fmtDate(iso: string, withYear = true): string {
  const d = new Date(iso + (iso.length === 10 ? 'T12:00:00' : ''))
  if (!iso || isNaN(d.getTime())) return '–' // the documents give no date
  return `${d.getDate()} ${MON[d.getMonth()]}` + (withYear ? ` ${d.getFullYear()}` : '')
}
/** The ISO day of a date written as fmtDate writes it, such as "21 dec 2026": null when nothing is written, undefined
 * when the words are no such day. */
export function parseDate(text: string): string | null | undefined {
  const parts = text.trim().split(' ').filter(Boolean)
  if (!parts.length) return null
  const [d, m, y] = parts.map((p) => p.toLowerCase())
  const month = MON.indexOf(m ?? '')
  const day = new Date(Date.UTC(Number(y), month, Number(d)))
  const same = day.getUTCFullYear() === Number(y) && day.getUTCMonth() === month && day.getUTCDate() === Number(d)
  return parts.length === 3 && month >= 0 && Number(y) >= 1000 && same ? day.toISOString().slice(0, 10) : undefined
}
export const plural = (n: number, one: string, many: string) => `${fmtNum(n)} ${n === 1 ? one : many}`
