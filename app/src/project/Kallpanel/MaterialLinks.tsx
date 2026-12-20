import { refLabel } from '../../lib/refs'
import { origin } from '../../lib/truth'
import type { Krav, Product, ProjectBundle } from '../../types/bundle'
import { fmtQ } from '../tabs/parts/ov-shared'

function purchaseQuantity(p: Product) {
  if (p.q == null || p.lvl === 'SM') return 'Mängd okänd'
  return `${fmtQ(p.q)} ${p.unit} · ${origin(p.lvl, p.q, true)?.label}`
}

export function PurchaseFacts({ p, b, select }: { p: Product; b: Pick<ProjectBundle, 'qualityReview' | 'flags'>; select: (sel: string) => void }) {
  if (!b.qualityReview) return null
  const e = p.estimate
  const range = p.lvl === 'A' && e && e.q === p.q && e.lo >= 0 && e.lo < e.hi && e.lo <= e.q && e.q <= e.hi && e.basis.trim()
  // closing.review_quality copies the product's posts and appends a dash for each ID collision.
  const key = 'supply-' + p.id
  const supply = p.posts.length > 0 && b.flags.find((f) => f.internal && f.id === key.padEnd(f.id.length, '-')
    && f.posts.length === p.posts.length && f.posts.every((nr, i) => nr === p.posts[i]))
  return (
    <div style={{ marginTop: 10, fontSize: 13, lineHeight: 1.5 }}>
      <div className="num" data-testid="product-quantity">{purchaseQuantity(p)}</div>
      {supply && <button className="b hov" type="button" data-testid="product-supply-review" onClick={() => select('f:' + supply.id)}
        style={{ marginTop: 3, textAlign: 'left', textDecoration: 'underline', textUnderlineOffset: 3 }}>Kontrollera leveransansvaret →</button>}
      {range && <div data-testid="product-estimate">Antaget intervall {fmtQ(e.lo)}–{fmtQ(e.hi)} {p.unit} · {e.basis}</div>}
      {!p.refs.length && <div>Ingen kontrollerad källa</div>}
    </div>
  )
}

type Props = {
  item: Product | Krav
  b: Pick<ProjectBundle, 'qualityReview' | 'krav' | 'products' | 'docs'>
  select: (sel: string) => void
}

/** A named link to a purchase row is a proposal. Its quantity may serve several requirements. */
export function MaterialLinks({ item, b, select }: Props) {
  if (!b.qualityReview) return null
  const fromKrav = 'cat' in item
  if (fromKrav && item.cat !== 'material') return null
  const matches = (p: Product, k: Krav) => k.cat === 'material' && p.materialIds?.includes(k.id) && k.posts?.some((nr) => p.posts.includes(nr))
  const rows = fromKrav ? b.products.filter((p) => matches(p, item)) : b.krav.filter((k) => matches(item, k))
  const short = (d: string) => b.docs.find((doc) => doc.id === d)?.short ?? d
  return (
    <div style={{ borderTop: '1px solid var(--row)', marginTop: 12, paddingTop: 10, fontSize: 13, lineHeight: 1.45 }}>
      <div style={{ color: 'var(--ink-2)' }}>
        {rows.length
          ? fromKrav ? 'Kopplade inköpsrader · kontrollera mängderna' : 'Kopplade materialkrav'
          : fromKrav ? 'Ingen direkt kopplad inköpsrad.' : 'Inget direkt kopplat materialkrav.'}
      </div>
      {rows.map((target) => {
        const material = 'cat' in target
        const posts = target.posts?.filter((nr) => item.posts?.includes(nr)) ?? []
        const source = target.refs[0] ? refLabel(target.refs[0], short) : 'Ingen kontrollerad källa'
        return (
          <button key={target.id} className="b hov" type="button" data-testid={`${material ? 'product-krav' : 'krav-product'}-${target.id}`}
            onClick={() => select(`${material ? 'k' : 'prod'}:${target.id}`)}
            style={{ display: 'block', width: '100%', padding: '7px 0', textAlign: 'left', overflowWrap: 'anywhere' }}>
            <span style={{ display: 'block' }}>{material ? target.text : target.name} →</span>
            {!material && <span className="num" style={{ display: 'block' }}>{purchaseQuantity(target)}</span>}
            <span style={{ color: 'var(--ink-2)', fontSize: 12.5 }}>{posts.length > 1 ? 'Poster' : 'Post'} {posts.join(', ')} · {source}</span>
          </button>
        )
      })}
    </div>
  )
}
