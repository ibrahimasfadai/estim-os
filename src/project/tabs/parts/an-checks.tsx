/** The Anbud tab's "Kontroll" card (reference design anbChecks). Checks only; never a price. */
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { ChevronRight } from 'lucide-react'
import { fmtH } from '../../../lib/format'
import { areaKeyOf, liveHours, questionsDeadlineText } from '../../../export/model'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { useProject } from '../../context'

type State = 'ok' | 'warn'
interface Check { id: string; label: string; sub: string; state: State; go?: () => void }

/** "A, B, C och 2 till." */
const list = (xs: string[], n = 3) => xs.length <= n ? xs.join(', ') + '.' : `${xs.slice(0, n).join(', ')} och ${xs.length - n} till.`
const kvar = (xs: string[]) => `Kvar: ${list(xs)}`

const focusField = (id: string | undefined) => {
  if (!id) return
  const el = document.getElementById(`anb-${id}`) as HTMLInputElement | null
  if (!el) return
  el.scrollIntoView({ block: 'center', behavior: 'smooth' })
  el.focus({ preventScroll: true })
}

export function useChecks(): Check[] {
  const { id, b, calc, st } = useProject()
  const nav = useNavigate()
  const goTab = (t: string) => () => nav(`/p/${id}/${t}`)
  const fields = b.anbud.sections.flatMap((s) => s.fields ?? [])
  const prices = fields.filter((f) => f.kind === 'price')
  const typedIn = (fid: string) => !!st.anbud[fid]?.trim()
  const out: Check[] = []

  if (prices.length) {
    const empty = prices.filter((f) => !typedIn(f.id))
    out.push(empty.length
      ? { id: 'pris', label: `${prices.length - empty.length} av ${prices.length} prisfält ifyllda`, sub: kvar(empty.map((f) => f.label)), state: 'warn', go: () => focusField(empty[0].id) }
      : { id: 'pris', label: 'Alla prisfält ifyllda', sub: prices.length === 1 ? `${prices[0].label}.` : `${prices.length} fält med ert pris.`, state: 'ok' })
  }

  // Hours in the form against the calc: area split (Post.area) or the field that carries the whole job.
  const areaFields = fields.filter((f) => f.kind === 'price' && areaKeyOf(b, f))
  const totalField = prices.find((f) => f.hours != null && liveHours(b, calc, f) === calc.total)
  if (areaFields.length || totalField) {
    const formH = areaFields.length ? areaFields.reduce((t, f) => t + (liveHours(b, calc, f) ?? 0), 0) : calc.total
    const ok = Math.abs(formH - calc.total) < 1
    out.push({ id: 'timmar', label: ok ? 'Timmarna stämmer med kalkylen' : 'Timmarna skiljer från kalkylen', sub: `${fmtH(formH)} h i formuläret, ${fmtH(calc.total)} h i kalkylen.`, state: ok ? 'ok' : 'warn', go: goTab('moment') })
  }

  const texts = fields.filter((f) => f.kind === 'text')
  if (texts.length) {
    const empty = texts.filter((f) => !typedIn(f.id))
    out.push(empty.length
      ? { id: 'text', label: `${texts.length - empty.length} av ${texts.length} uppgifter ifyllda`, sub: kvar(empty.map((f) => f.label)), state: 'warn', go: () => focusField(empty[0].id) }
      : { id: 'text', label: 'Alla uppgifter ifyllda', sub: list(texts.map((f) => f.label)), state: 'ok' })
  }

  const missing = b.posts.filter((p) => { const c = calc.posts[p.nr]; return !p.outside && c && c.lvl === 'SM' && c.q == null })
  out.push(missing.length
    ? { id: 'mangd', label: `${missing.length} ${missing.length === 1 ? 'post saknar' : 'poster saknar'} mängd`, sub: `Räknas inte in i timmarna: ${list(missing.map((p) => p.nr))}`, state: 'warn', go: goTab('moment') }
    : { id: 'mangd', label: 'Alla mängder ifyllda', sub: 'Inga poster utan mängd i timmarna.', state: 'ok' })

  const sp = b.posts.filter((p) => calc.posts[p.nr]?.lvl === 'SP' && !st.accepted[p.nr])
  if (sp.length) out.push({ id: 'forslag', label: `${sp.length} förslag att granska`, sub: `Poster ${list(sp.map((p) => p.nr), 4)}`, state: 'warn', go: goTab('moment') })

  if (b.questions.length) {
    const sent = b.questions.filter((q) => st.sent[q.id]).length
    const dl = questionsDeadlineText(b.meta.questionsDeadline) || b.copy.frDeadline || 'Frågorna till beställaren.'
    out.push({ id: 'fragor', label: `${sent} av ${b.questions.length} frågor skickade`, sub: dl.endsWith('.') ? dl : dl + '.', state: sent === b.questions.length ? 'ok' : 'warn', go: goTab('fragor') })
  }
  return out
}

export function AnChecks({ compact = false }: { compact?: boolean }) {
  const checks = useChecks()
  const open = checks.filter((c) => c.state !== 'ok').length
  const [shown, setShown] = useState(!compact)
  const status = (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
      <StatusGlyph kind={open ? 'half' : 'check'} />{open ? `${open} att åtgärda` : 'Klart att skicka'}
    </span>
  )
  const headStyle = { padding: '14px 18px', borderBottom: shown ? '1px solid var(--row)' : 0, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, width: '100%' } as const
  return (
    <section className="card" data-testid="anbud-checks" style={{ overflow: 'hidden' }}>
      {compact ? (
        <button type="button" className="b hov" aria-expanded={shown} onClick={() => setShown(!shown)} style={headStyle}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
            <ChevronRight size={16} strokeWidth={1.6} style={{ color: 'var(--arrow)', transform: shown ? 'rotate(90deg)' : 'none', transition: 'transform .15s', flex: 'none' }} />
            <span style={{ fontSize: 15, fontWeight: 500 }}>Kontroll</span>
            {!shown && <span className="ell" style={{ fontSize: 13.5, color: 'var(--ink-2)' }}>{checks.filter((c) => c.state !== 'ok').map((c) => c.label).join(' · ')}</span>}
          </span>
          {status}
        </button>
      ) : (
        <div style={headStyle}><span style={{ fontSize: 15, fontWeight: 500 }}>Kontroll</span>{status}</div>
      )}
      {shown && <div style={compact ? { display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0,1fr))' } : undefined}>
      {checks.map((c) => {
        const inner = (
          <>
            <span style={{ width: 16, display: 'flex', justifyContent: 'center', paddingTop: 6, flex: 'none' }}><StatusGlyph kind={c.state === 'ok' ? 'check' : 'half'} /></span>
            <span style={{ minWidth: 0 }}>
              <span className="num" style={{ display: 'block', fontSize: 14, fontWeight: 500, color: 'var(--ink)' }}>{c.label}</span>
              <span className="num" style={{ display: 'block', fontSize: 13, color: 'var(--ink-2)', marginTop: 2, lineHeight: 1.45, whiteSpace: 'normal' }}>{c.sub}</span>
            </span>
          </>
        )
        const st = { display: 'flex', gap: 10, alignItems: 'flex-start', width: '100%', padding: '12px 18px', borderBottom: '1px solid var(--row)', ...(compact ? { borderRight: '1px solid var(--row)' } : null) } as const
        return c.go
          ? <button key={c.id} type="button" className="b hov" data-testid={`anbud-check-${c.id}`} onClick={c.go} style={st}>{inner}</button>
          : <div key={c.id} data-testid={`anbud-check-${c.id}`} style={st}>{inner}</div>
      })}
      </div>}
    </section>
  )
}
