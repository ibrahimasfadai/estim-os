import { useState } from 'react'
import { fmtNum, plural } from '../../../lib/format'
import { refLabel } from '../../../lib/refs'
import { internalChecks } from '../../../lib/truth'
import type { Flag } from '../../../types/bundle'
import { useProject } from '../../context'
import { Arrow, H3, ONLY_ASSUMED, ONLY_REVIEW, useGoTab } from './ov-shared'

/** Internal flags never enter the client-facing question and reservation lists. */
function InternalChecks({ flags }: { flags: Flag[] }) {
  const { select, sel, doc } = useProject()
  const [open, setOpen] = useState(false)
  if (!flags.length) return null
  const forms = flags.filter((f) => f.id.startsWith('form-review-')).length
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)} style={{ borderTop: '1px solid var(--row)', marginTop: 14 }}>
      <summary data-testid="quality-checks" style={{ cursor: 'pointer', paddingTop: 12, color: 'var(--ink)' }}>
        {plural(flags.length, 'intern kontrollpunkt', 'interna kontrollpunkter')} · endast för kalkylatorn
        {forms > 0 && <span> · {fmtNum(forms)} gäller anbudsformuläret</span>}
      </summary>
      {open && (
        <div style={{ maxHeight: 340, overflow: 'auto', marginTop: 8 }}>
          {flags.map((f) => (
            <button type="button" className="b hov" key={f.id} data-testid={`quality-flag-${f.id}`}
              onClick={() => select('f:' + f.id)} aria-pressed={sel === 'f:' + f.id}
              style={{ display: 'block', width: '100%', textAlign: 'left', padding: '10px 6px', borderTop: '1px solid var(--row)', lineHeight: 1.5, overflowWrap: 'anywhere' }}>
              <span style={{ fontSize: 14, fontWeight: 500 }}>{f.title}</span>
              <span style={{ display: 'block', fontSize: 13, color: 'var(--ink-2)' }}>{f.desc}</span>
              <span style={{ fontSize: 13, color: 'var(--ink-2)', textDecoration: f.refs.length ? 'underline' : undefined, textUnderlineOffset: 3 }}>
                {f.refs.length ? refLabel(f.refs[0], (d) => doc(d)?.short ?? d) : 'Ingen kontrollerad källa'}
              </span>
            </button>
          ))}
        </div>
      )}
    </details>
  )
}

function CalculationLinks() {
  const { b } = useProject()
  const go = useGoTab()
  const checks = b.qualityReview?.calculations
  if (!checks) return null
  const posts = b.posts.filter((p) => checks[p.nr])
  if (!posts.length) return null
  const open = posts.filter((p) => checks[p.nr].status === 'open')
  const supported = posts.filter((p) => checks[p.nr].status === 'supported')
  return (
    <details style={{ borderTop: '1px solid var(--row)', marginTop: 14 }}>
      <summary data-testid="quality-calculations" style={{ cursor: 'pointer', paddingTop: 12, color: 'var(--ink)' }}>
        Mängdkontroll vid läsningen · {plural(posts.length, 'post', 'poster')}{open.length > 0 && ` · ${fmtNum(open.length)} att granska`}
      </summary>
      <div style={{ maxHeight: 300, overflow: 'auto', marginTop: 8 }}>
        {[...open, ...supported].map((p) => (
          <button type="button" className="b hov" key={p.nr} data-testid={`quality-calculation-${p.nr}`} onClick={() => go('moment', 'p:' + p.nr)}
            style={{ display: 'block', width: '100%', textAlign: 'left', padding: '9px 6px', borderTop: '1px solid var(--row)', lineHeight: 1.5, overflowWrap: 'anywhere' }}>
            <span style={{ fontSize: 14, fontWeight: 500 }}>Post {p.nr} · {p.name} <Arrow /></span>
            <span style={{ display: 'block', fontSize: 13, color: 'var(--ink-2)' }}>{checks[p.nr].status === 'supported' ? 'Förslaget stämde med summan av delarna.' : checks[p.nr].reason || 'Behöver granskas.'}</span>
          </button>
        ))}
      </div>
    </details>
  )
}

export function ReviewCard() {
  const { b, calc } = useProject()
  const go = useGoTab()
  const review = b.qualityReview
  if (!review) return null
  const count = Object.keys(review.unresolved).length
  const flags = internalChecks(b.flags)
  const percentages = b.posts.some((p) => p.pctOf)
  const assumed = <span className="num" data-testid="quality-hours">{fmtNum(calc.seg.A, 1)} av {fmtNum(calc.total, 1)} h ligger på poster med antagen mängd{percentages && ' eller procentsats'}</span>
  return (
    <section className="card" aria-labelledby="review-title" data-testid="quality-review" style={{ padding: '18px 24px', fontSize: 13.5, lineHeight: 1.5, color: 'var(--ink-2)' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <H3 id="review-title">Att granska i kalkylen</H3>
        {count > 0 && <button className="btnp num" data-testid="quality-open" onClick={() => go('krav', null, ONLY_REVIEW)}>Granska {fmtNum(count)} krav →</button>}
      </div>
      <div style={{ marginTop: 6 }}>
        {calc.seg.A > 0
          ? <button className="b" data-testid="quality-assumptions" onClick={() => go('moment', null, ONLY_ASSUMED)} style={{ fontSize: 14, textAlign: 'left', color: 'var(--ink)' }}>{assumed} <Arrow /></button>
          : assumed}
        {percentages && <div data-testid="quality-percent-note">Timmarna grupperas efter varje posts egen nivå. Ett angivet procentpåslag kan beräknas på timmar som bygger på antaganden.</div>}
        {calc.missing.length > 0 && <div>{plural(calc.missing.length, 'post saknar', 'poster saknar')} mängd och ingår inte i timmarna.</div>}
      </div>
      <div className="num" style={{ marginTop: 6 }}>
        Vid läsningen återstod {plural(review.unresolvedTallies, 'mängduppgift', 'mängduppgifter')} att stämma av.{' '}
        <span data-testid="quality-post-assumptions">{plural(review.undocumentedAssumptions, 'kalkylpost saknade', 'kalkylposter saknade')} fullständigt underlag för antagandet.</span>{' '}
        {review.assumedPurchases != null && <span data-testid="quality-assumed-purchases">{plural(review.assumedPurchases, 'inköpsrad hade', 'inköpsrader hade')} antagen mängd.</span>}
        {count > 0 && ' Krav som saknar täckning kan påverka totalsumman.'}
      </div>
      <CalculationLinks />
      <InternalChecks flags={flags} />
    </section>
  )
}
