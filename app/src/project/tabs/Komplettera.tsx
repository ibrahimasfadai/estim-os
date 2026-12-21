// Komplettera (prototype §17): what holds a private reading's download back, each item settled where it is listed. Only
// a quantity the reading did not give holds it back (api/review.py); requirements without a post block nothing and get
// one link to Leveranskrav.
import { Navigate } from 'react-router'
import { useProject } from '../context'
import { kravKey } from '../../lib/truth'
import { MAIN } from './parts/an-ui'
import { NumInput } from './parts/mo-input'
import { fmtQ, useGoTab } from './parts/ov-shared'

const CARD = { overflow: 'hidden', marginBottom: 14 } as const
const ROW = { display: 'flex', alignItems: 'center', gap: 14, padding: '14px 20px', borderTop: '1px solid var(--row)' } as const
const TITLE = { fontSize: 14, fontWeight: 500, color: 'var(--ink)' } as const
const SUB = { fontSize: 13, color: 'var(--ink-2)', marginTop: 3 } as const

function Circle({ done }: { done: boolean }) {
  return (
    <span aria-hidden style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', width: 22, height: 22, borderRadius: '50%', flex: 'none', boxShadow: `inset 0 0 0 1.5px ${done ? '#5E8A70' : '#C9C8C2'}` }}>
      {done && <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#5E8A70" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>}
    </span>
  )
}

function Group({ title, badge, tone, children }: { title: string; badge: string; tone?: 'open' | 'done'; children: React.ReactNode }) {
  const color = tone === 'open' ? '#B5564A' : tone === 'done' ? '#5E8A70' : 'var(--ink-2)'
  return (
    <section className="card" aria-label={title} style={CARD}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, padding: '16px 20px 14px' }}>
        <h2 style={{ margin: 0, fontSize: 15, fontWeight: 500, color: 'var(--ink)' }}>{title}</h2>
        <span className="num" style={{ fontSize: 12.5, color }}>{badge}</span>
      </div>
      {children}
    </section>
  )
}

export default function Komplettera() {
  const { id, b, review, edits, correct } = useProject()
  const goTab = useGoTab()
  if (!review) return <Navigate to={`/p/${id}/oversikt`} replace />
  const open = new Set(review.blocked)
  const posts = review.posts.filter((p) => p.missing).sort((x, y) => Number(!open.has(x.nr)) - Number(!open.has(y.nr)))
  const left = posts.filter((p) => open.has(p.nr)).length
  const krav = b.krav.filter((k) => kravKey(k) === 'utan').length
  return (
    <div style={MAIN} data-testid="komplettera">
      {posts.length > 0 && (
        <section className="card" style={{ ...CARD, display: 'flex', alignItems: 'center', gap: 22, padding: '18px 22px' }}>
          <span style={{ display: 'inline-flex', alignItems: 'baseline', gap: 8, flex: 'none' }}>
            <span className="num" data-testid="komp-count" style={{ fontSize: 26, fontWeight: 500, color: 'var(--ink)', letterSpacing: '-0.01em' }}>{posts.length - left} av {posts.length}</span>
            <span style={{ fontSize: 13, color: 'var(--ink-2)' }}>klara</span>
          </span>
          <span aria-hidden style={{ flex: 1, height: 3, borderRadius: 2, background: 'var(--soft)', overflow: 'hidden' }}>
            <span style={{ display: 'block', height: '100%', width: `${(100 * (posts.length - left)) / posts.length}%`, background: 'var(--ink)' }} />
          </span>
        </section>
      )}
      {posts.length > 0 && (
        <Group title="Mängder som saknas" badge={left ? `${left} kvar` : 'Klart'} tone={left ? 'open' : 'done'}>
          {posts.map((p) => {
            const done = !open.has(p.nr)
            return (
              <div key={p.nr} data-testid={`komp-${p.nr}`} style={ROW}>
                <Circle done={done} />
                <span style={{ flex: 1, minWidth: 0 }}>
                  <span style={{ display: 'flex', alignItems: 'baseline', gap: 8, minWidth: 0 }}>
                    <span className="num" style={{ flex: 'none', fontSize: 12, color: 'var(--ink-2)', background: 'var(--chip)', borderRadius: 6, padding: '1px 6px' }}>{p.nr}</span>
                    <span className="ell" style={TITLE}>{p.name}</span>
                  </span>
                  {done && p.q != null && <span className="num" style={{ display: 'block', ...SUB }}>Ifylld {fmtQ(p.q)} {p.unit}</span>}
                </span>
                {!done && edits !== 'none' && <NumInput value={null} format={fmtQ} placeholder="Saknas" label={`Mängd för ${p.name}`} testId={`komp-q-${p.nr}`} width={96}
                  suffix={p.unit} onCommit={(q) => correct(p.nr, q)} />}
              </div>
            )
          })}
        </Group>
      )}
      {krav > 0 && (
        <Group title="Leveranskrav" badge="Leveranskrav">
          <div style={ROW}>
            <Circle done={false} />
            <span style={{ flex: 1, minWidth: 0 }}>
              <span style={{ display: 'block', ...TITLE }}>{krav} leveranskrav utan egen post</span>
              <span style={{ display: 'block', ...SUB }}>Leveranskrav utan egen post i kalkylen.</span>
            </span>
            <button className="btnp" data-testid="komp-krav" onClick={() => goTab('krav')} style={{ height: 36, padding: '0 14px', fontSize: 13, flex: 'none' }}>Visa leveranskrav</button>
          </div>
        </Group>
      )}
    </div>
  )
}
