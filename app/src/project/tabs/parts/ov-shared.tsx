// Owner: U2. Small shared pieces for Översikt, Moment and Inställningar.
import type { CSSProperties, ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useProject } from '../../context'
import type { Seg } from '../../../types/calc'
import type { Ref } from '../../../types/bundle'
import { fmtNum } from '../../../lib/format'
import { weeksFor } from '../../../lib/calc'
import type { CalcResult } from '../../../types/calc'
import { refLabel } from '../../../lib/refs'
import { segOrigin } from '../../../lib/truth'

/** Navigate to another project tab, optionally with a selection. Keeps the other query params. */
export function useGoTab() {
  const { id } = useProject()
  const nav = useNavigate()
  const loc = useLocation()
  return (tab: string, sel?: string | null) => {
    const p = new URLSearchParams(loc.search)
    if (sel !== undefined) { if (sel) p.set('sel', sel); else p.delete('sel') }
    p.delete('doc'); p.delete('p')
    const qs = p.toString()
    nav(`/p/${id}/${tab}${qs ? '?' + qs : ''}`)
    try { window.scrollTo(0, 0) } catch { /* ignore */ }
  }
}

/** Hours with one decimal when below 1 000 and not whole: 453,8 · 16 · 2 264 */
export function fmtH1(n: number): string {
  const r = Math.round(n * 10) / 10
  if (Math.abs(r) >= 1000 || Number.isInteger(r)) return fmtNum(Math.round(r))
  return fmtNum(r, 1)
}
/** Quantities: up to two decimals, no trailing zeros. */
export function fmtQ(n: number): string {
  const r = Math.round(n * 100) / 100
  if (Number.isInteger(r)) return fmtNum(r)
  return fmtNum(r, Math.round(r * 10) / 10 === r ? 1 : 2)
}
/** Parse what the estimator typed: "0,55", "1 200", "10 %". */
export function parseNum(s: string): number | null {
  const t = s.replace(/\s|%|h/g, '').replace(',', '.').replace('−', '-')
  if (!t) return null
  const v = Number(t)
  return Number.isFinite(v) ? v : null
}

export const SEG_ORDER: Seg[] = ['B', 'R', 'I', 'A', 'S']
export const SEG_COLOR: Record<Seg, string> = { B: 'var(--seg-B)', R: 'var(--seg-R)', I: 'var(--seg-I)', A: 'var(--seg-A)', S: 'var(--seg-S)' }
export const SEG_LABEL: Record<Seg, [string, string]> = {
  B: ['Står i underlaget', 'Bekräftad'],
  R: ['Räknat ur ritning', 'Räknad'],
  I: ['Satt av dig', 'Satt av dig'],
  A: ['Inte i underlaget', 'Antagen'],
  S: ['Saknas', 'Mängd saknas'],
}
/** Legend label of an hours segment. */
export const segLabel = (k: Seg) => segOrigin(k)?.label ?? SEG_LABEL[k][0]

/** Flex segment bar (hours hero 10px, moment rows 18px). */
export function SegBar({ seg, height = 10, gap = 4, radius = 6, width }: { seg: Record<Seg, number>; height?: number; gap?: number; radius?: number; width?: string }) {
  const parts = SEG_ORDER.filter((k) => seg[k] > 0.05)
  return (
    <span style={{ display: 'flex', gap, height, width: width ?? '100%' }}>
      {parts.map((k) => <span key={k} style={{ display: 'block', height: '100%', borderRadius: radius, background: SEG_COLOR[k], flex: `${Math.max(1, Math.round(seg[k]))} 1 0` }} />)}
    </span>
  )
}
export const Dot = ({ c, size = 9 }: { c: string; size?: number }) => <span aria-hidden style={{ display: 'inline-block', width: size, height: size, borderRadius: '50%', flex: 'none', background: c }} />

/** Card heading, as in the reference design: "Inte i underlaget", "Moment". */
export const H3 = ({ id, children }: { id?: string; children: ReactNode }) => <h2 id={id} style={{ margin: 0, fontSize: 17, fontWeight: 400, color: 'var(--ink)' }}>{children}</h2>

/** Overview H2: "Vad ska <b>göras</b>". */
export function H2({ id, pre, strong, post }: { id?: string; pre: string; strong: string; post?: string }) {
  return <h2 id={id} style={{ margin: 0, fontSize: 22, fontWeight: 300, letterSpacing: '-0.01em', color: 'var(--ink)' }}>{pre} <span style={{ fontWeight: 500 }}>{strong}</span>{post ? ' ' + post : ''}</h2>
}

export const Arrow = () => <span style={{ color: 'var(--arrow)' }}>→</span>
export const Chev = () => <span aria-hidden style={{ color: 'var(--arrow)', fontSize: 14 }}>›</span>

/** Hero number with a small unit: 4 334 h */
export function Big({ n, unit = 'h', size, unitSize, ls = '-0.03em', style }: { n: string; unit?: string; size: number; unitSize: number; ls?: string; style?: CSSProperties }) {
  return (
    <span className="num" style={{ fontSize: size, fontWeight: 200, letterSpacing: ls, lineHeight: 1, color: 'var(--ink)', ...style }}>
      {n}{unit && <span style={{ fontSize: unitSize, fontWeight: 300, letterSpacing: 0, verticalAlign: 'top', position: 'relative', top: Math.round(size * 0.06), marginLeft: Math.max(3, Math.round(size * 0.06)) }}>{unit}</span>}
    </span>
  )
}

/** Short source label for a ref: "E-BSK s. 13". */
export function useRefLabel() {
  const { b } = useProject()
  return (r: Ref) => refLabel(r, (d) => b.docs.find((x) => x.id === d)?.short ?? d)
}

/** Small grey chip used for refs and post numbers. */
export function MiniChip({ children, onClick, title, testId, mono }: { children: ReactNode; onClick?: (e: React.MouseEvent) => void; title?: string; testId?: string; mono?: boolean }) {
  const st: CSSProperties = { display: 'inline-flex', alignItems: 'center', gap: 6, height: 24, padding: '0 9px', borderRadius: mono ? 6 : 999, background: 'var(--chip)', fontSize: 12.5, color: 'var(--ink)', whiteSpace: 'nowrap', boxShadow: mono ? 'inset 0 0 0 1px rgba(0,0,0,.07)' : undefined }
  if (!onClick) return <span className="num" style={st} title={title} data-testid={testId}>{children}</span>
  return <button type="button" className="b num hovp" style={st} title={title} data-testid={testId} onClick={(e) => { e.stopPropagation(); onClick(e) }}>{children}</button>
}

/** "6 dec kl 14.05" */
export function revWhen(iso: string): string {
  const t = new Date(iso); if (isNaN(+t)) return ''
  const M = ['jan', 'feb', 'mar', 'apr', 'maj', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec']
  return `${t.getDate()} ${M[t.getMonth()]} kl ${String(t.getHours()).padStart(2, '0')}.${String(t.getMinutes()).padStart(2, '0')}`
}

/** Plural of the KPI label for "h per lgh": lägenheter -> lgh, laddpunkter -> laddpunkt. */
export function kpiUnit(label: string): string | null {
  const l = label.toLowerCase()
  if (/^lägenhet/.test(l) || l === 'lgh') return 'lgh'
  const M: Record<string, string> = { laddpunkter: 'laddpunkt', laddplatser: 'laddplats', laddboxar: 'laddbox', lokaler: 'lokal', bostäder: 'bostad' }
  return M[l] ?? null
}

/** Crew time for m montörer: short jobs in working days, longer ones in weeks (same rule as calc.weeks). */
export function crewSpan(calc: CalcResult, m: number): { n: number; unit: string; short: string } {
  const w = calc.siteHours / (Math.max(1, m) * calc.hoursPerWeek)
  if (w < 1.5) { const d = Math.max(1, Math.ceil(w * 5)); return { n: d, unit: d === 1 ? 'arbetsdag' : 'arbetsdagar', short: 'd' } }
  const n = m === calc.mont ? calc.weeks : weeksFor(calc, m)
  return { n, unit: n === 1 ? 'vecka' : 'veckor', short: 'v' }
}

/** The series factor: a negative % post over the typrum (Ekorren 2.9). pct is the reduction in %, posts the posts it covers. */
export function serieOf(b: { posts: { nr: string; name: string; unit: string; t: number; pctOf?: { posts?: string[]; secs?: string[] } }[] }, rate?: (nr: string) => number) {
  const p = b.posts.find((x) => x.unit === '%' && /serie/i.test(x.name) && x.pctOf)
  if (!p) return null
  const t = rate ? rate(p.nr) : p.t
  const covers = (nr: string, sec: string) => !!(p.pctOf!.posts?.includes(nr) || p.pctOf!.secs?.includes(sec))
  return { nr: p.nr, pct: Math.round(-t * 1000) / 10, covers }
}
