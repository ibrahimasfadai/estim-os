/** Mängdunderlag: what the drawings print for a post beside the post's own number, a line for each post. A click opens the
 * post's card, where the number is taken, and shows how many there are of each label. */
import { Fragment, useState } from 'react'
import { drawn } from '../../../lib/drawn'
import { plural } from '../../../lib/format'
import { LV } from '../../../ui/level'
import { useProject } from '../../context'
import { CardHead, SEL_BG, rowKeys } from './an-ui'
import { fmtQ } from './ov-shared'

const row = { display: 'grid', gridTemplateColumns: '32px minmax(0,1fr) 64px 100px', gap: 12, padding: '11px 18px', borderBottom: '1px solid var(--row)', fontSize: 13.5, lineHeight: 1.4 } as const
const right = { textAlign: 'right' } as const

export function MaDrawn() {
  const { b, calc, sel, select } = useProject()
  const [open, setOpen] = useState(sel)
  const posts = b.posts.flatMap((p) => { const count = drawn(b, p.nr); return count ? [{ p, key: `p:${p.nr}`, q: calc.posts[p.nr]?.q, ...count }] : [] })
  if (!posts.length) return null
  return (
    <section className="card" data-testid="ma-drawn" style={{ overflow: 'hidden', marginBottom: 16 }}>
      <CardHead title={LV.R.label} count={plural(posts.length, 'post', 'poster')} />
      <div style={{ ...row, padding: '8px 18px', fontSize: 12, color: 'var(--ink-2)', borderTop: '1px solid var(--head)' }}>
        <span /><span>Vad</span><span style={right}>Antal</span><span style={right}>Ritningen visar</span>
      </div>
      {posts.map(({ p, key, q, n, kinds }) => (
        <Fragment key={key}>
          <div data-testid={`ma-drawn-${p.nr}`} aria-expanded={open === key} {...rowKeys(() => { setOpen(open === key ? null : key); select(key) })} className="hov" style={{ ...row, cursor: 'pointer', ...(sel === key ? SEL_BG : null) }}>
            <span className="num" style={{ color: 'var(--ink-2)' }}>{p.nr}</span><span>{p.name}</span>
            <span className="num" style={right}>{q == null ? '–' : fmtQ(q)}</span><span className="num" style={right}>{fmtQ(n)}</span>
          </div>
          {open === key && kinds.map(([label, k]) => <div key={label} style={row}><span /><span>{label}</span><span /><span className="num" style={right}>{fmtQ(k)}</span></div>)}
        </Fragment>
      ))}
    </section>
  )
}
