// Owner: U2. Risk hour ranges relative to the calc: "+0–45 h", "−90 / +150 h".
import { fmtNum, fmtRange } from '../../../lib/format'
export function riskRange(lo: number, hi: number): string {
  if (lo < 0 && hi > 0) return `−${fmtNum(Math.abs(Math.round(lo)))} / +${fmtNum(Math.round(hi))} h`
  if (lo < 0 && hi <= 0) return lo === hi ? `−${fmtNum(Math.abs(Math.round(lo)))} h` : `−${fmtNum(Math.abs(Math.round(hi)))}–${fmtNum(Math.abs(Math.round(lo)))} h`
  if (lo === 0 && hi > 0) return `+0–${fmtNum(Math.round(hi))} h`
  return fmtRange(lo, hi)
}
/** "+40 till +1 777 h" */
export function sumRange(lo: number, hi: number): string {
  const s = (v: number) => (v < 0 ? '−' : '+') + fmtNum(Math.abs(Math.round(v)))
  return `${s(lo)} till ${s(hi)} h`
}
