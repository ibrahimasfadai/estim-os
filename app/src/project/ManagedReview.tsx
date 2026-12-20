import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useMe, type Draft } from '../app/me'
import { Link, NavLink } from 'react-router'
import { ArrowLeft, Check, Download, Pencil, RefreshCw } from 'lucide-react'
import type { CheckItem, Flag, Krav, Post, Product, Ref } from '../types/bundle'
import type { Preview } from '../app/preview'
import { api, runPath, type Unfinished } from '../projects'
import { download } from '../export/download'
import { Citation } from '../screens/ReadingPreview'
import { origin } from '../lib/truth'
import { projectTabs } from '../app/nav'
import './review.css'

type Source = Preview['rows'][number]['refs'][number]
type Change = { seq: number; number: number; at: string; who: string; nr: string | null; before: number | null; quantity: number | null }
type Review = {
  revision: string; number: number; attempt: string; role: 'owner' | 'editor' | 'viewer'
  approved: boolean; blocked: string[]; hours: number; history: Change[]
  posts: (Post & { h: number; included: boolean; corrected: boolean; whole: boolean; original: number | null })[]
  products: Product[]; sources: Source[]; krav: Krav[]; flags: Flag[]; checklist: CheckItem[]
}
const number = new Intl.NumberFormat('sv-SE', { maximumSignificantDigits: 15 })
const show = (n: number | null) => n === null ? 'Okänd' : number.format(n)
const key = (r: Ref) => JSON.stringify([r.d, r.p, r.line, r.endLine, r.q])
const checkState = { med: 'Ingår', saknas: 'Saknas', ingarej: 'Ingår ej', utanfor: 'Utanför totalen' }
const tabs = [...projectTabs(null).filter(t => ['moment', 'inkop', 'krav', 'underlag'].includes(t.key)), { key: 'historik', label: 'Historik' }]

/** Managed results have no pin, local bundle cache or browser outbox. Only a committed response changes the figures. */
export default function ManagedReview({ entry, tab }: { entry: Unfinished; tab: string }) {
  const url = runPath(entry.id, entry.run_id) + '/review'
  const [review, setReview] = useState<Review>()
  const [draft, setDraft] = useState<Draft | undefined>(() => {
    const saved = useMe.getState().draft
    return saved?.slug === entry.id && saved.run === entry.run_id ? saved : undefined
  })
  useLayoutEffect(() => {
    useMe.setState({ draft })
    return () => useMe.setState({ draft: undefined })
  }, [draft])
  const [error, setError] = useState('')
  const [state, setState] = useState<'checking' | 'ready' | 'sending' | 'unverified'>('checking')
  const reading = useRef<AbortController | null>(null)
  const pending = useRef<{ controller: AbortController; recheck: boolean } | null>(null)
  const load = useCallback(() => {
    reading.current?.abort()
    const controller = new AbortController()
    reading.current = controller
    void api(url, { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]) }).then(async r => {
      if (!r.ok) throw new Error()
      const current: Review = await r.json()
      if (controller.signal.aborted) return
      setReview(current)
      if (current.role === 'viewer') setDraft(undefined)
      setState('ready')
    }).catch(() => {
      if (!controller.signal.aborted) setState('unverified')
    })
  }, [url])

  const refresh = useCallback(() => {
    // Let a decision finish before checking it. Never replay a decision to recover its reply.
    if (pending.current) pending.current.recheck = true
    else {
      setState('checking')
      load()
    }
  }, [load])

  useEffect(() => {
    const check = () => { if (!document.hidden) refresh() }
    const offline = () => {
      reading.current?.abort()
      if (pending.current) pending.current.recheck = true
      else setState('unverified')
    }
    load()
    window.addEventListener('focus', check)
    window.addEventListener('online', check)
    window.addEventListener('offline', offline)
    document.addEventListener('visibilitychange', check)
    return () => {
      window.removeEventListener('focus', check)
      window.removeEventListener('online', check)
      window.removeEventListener('offline', offline)
      document.removeEventListener('visibilitychange', check)
      reading.current?.abort()
      pending.current?.controller.abort()
    }
  }, [load, refresh])

  const verified = state === 'ready'
  const busy = state === 'sending'
  const conflict = draft && draft.revision !== review?.revision
  async function submit(action: 'approve' | 'correct' | 'export') {
    if (!review || !verified || pending.current || conflict) return
    reading.current?.abort()
    const controller = new AbortController()
    const request = { controller, recheck: false }
    pending.current = request
    setState('sending')
    setError('')
    try {
      const change = action === 'correct' && draft ? { nr: draft.nr, quantity: Number(draft.value.trim().replace(',', '.')) } : {}
      const r = await api(url + '/' + action, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ revision: review.revision, ...change }),
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]),
      })
      if (r.status === 400) return setError('Ange en ny positiv mängd. Antal i styck måste vara ett heltal.')
      if (r.status === 409) {
        request.recheck = true
        return setError('Kalkylen har ändrats eller är ofullständig. Kontrollera aktuell version.')
      }
      if (!r.ok) throw new Error()
      if (action === 'export') {
        const file = await r.blob()
        if (!controller.signal.aborted) download(file, `Kalkyl – version ${review.number}.xlsx`)
      } else {
        const updated: Review = await r.json()
        setReview(updated)
        setDraft(undefined)
      }
    } catch {
      request.recheck = true
      setError('Svaret uteblev. Kontrollera vad som sparats innan du fortsätter.')
    } finally {
      pending.current = null
      if (!controller.signal.aborted) {
        if (request.recheck) refresh()
        else setState('ready')
      }
    }
  }

  const warning = (error || state === 'unverified') && <div role="alert" className="review-line">{error}
    {state === 'unverified' && <>Aktuell version kunde inte kontrolleras.
      <button className="btn" onClick={refresh}><RefreshCw size={15} />Läs in igen</button>
    </>}
  </div>
  if (!review) return <main className="review">{warning || 'Hämtar kalkylen …'}</main>
  const canEdit = review.role !== 'viewer'
  const { attempt } = review
  const purchases = new Map<string, Product[]>()
  for (const product of review.products) for (const nr of product.posts) {
    const linked = purchases.get(nr) ?? []
    linked.push(product)
    purchases.set(nr, linked)
  }
  const sources = new Map(review.sources.map(r => [key(r), r]))
  function citations(refs: Ref[]) {
    return [...new Set(refs.map(key))].map(id => {
      const source = sources.get(id)
      return source && <FinalSource key={id} source={source} url={url} attempt={attempt} />
    })
  }
  const selected = tabs.find(t => t.key === tab) ?? tabs.find(t => t.key === 'moment')!
  const area = selected.key
  return <main className="review" data-testid="managed-review">
    <Link className="review-line lbl" to={`/p/${entry.id}/oversikt`}><ArrowLeft size={15} />Till läsningen</Link>
    <section className="card">
      <div className="review-line">
        <div aria-live="polite">
          <div className="lbl">Version {review.number} · {verified ? review.approved ? 'Godkänd' : 'Ej godkänd'
            : state === 'unverified' ? 'Senast visad' : 'Kontrollerar …'}{!canEdit && ' · Endast läsning'}</div>
          <div className="num review-hours" data-testid="review-hours">{show(review.hours)} h</div>
          <div className="lbl">{review.blocked.length ? 'Delsumma för beräknade poster' : 'Totalt i kalkylen'}</div>
        </div>
        {verified && review.approved && canEdit && <button className="btnp" disabled={!!draft} onClick={() => void submit('export')}>
          <Download size={16} />Exportera Excel</button>}
        {verified && !review.approved && !review.blocked.length && review.role === 'owner' &&
          <button className="btnp" disabled={!!draft} onClick={() => void submit('approve')}>
            <Check size={16} />Godkänn version {review.number}</button>}
        {verified && !review.approved && review.role === 'editor' && <span className="lbl">Projektägaren godkänner kalkylen.</span>}
      </div>
      {!!review.blocked.length && <details>
        <summary>Kan inte godkännas · {review.blocked.length} hinder</summary>
        <ul>{review.blocked.map((message, i) => <li key={i}>{message}</li>)}</ul>
      </details>}
      {!draft && warning}
    </section>
    <nav aria-label="Granskning">{tabs.map(t => <NavLink key={t.key} className="btn" to={`/p/${entry.id}/${t.key}`}
      onClick={e => { if (draft) { e.preventDefault(); setError('Spara eller avbryt mängdändringen först.') } }}>{t.label}</NavLink>)}</nav>
    <section className="card">
      <h2>{selected.label}</h2>
      {area === 'moment' && review.posts.map(p => <article key={p.nr} data-testid={'post-' + p.nr}>
        <div className="review-line"><strong>{p.nr} · {p.name}</strong><strong className="num">{p.included ? show(p.h) + ' h' : 'Utanför totalen'}</strong></div>
        <div className="review-line">
          <div>
            <span className="num">{show(p.q)} {p.unit === '%' ? 'h' : p.unit} × {p.unit === '%' ? show(p.t * 100) + ' %' : show(p.t) + ' h'}</span>
            <div className="lbl">{p.corrected ? `Ändrad från ${show(p.original)} ${p.unit}` : origin(p.lvl, p.q)?.label}</div>
          </div>
          {canEdit && p.included && p.unit !== '%' && !draft && <button className="btn" disabled={!verified}
            onClick={() => { setError(''); setDraft({ slug: entry.id, run: entry.run_id, nr: p.nr, value: String(p.q ?? '').replace('.', ','), revision: review.revision }) }}>
            <Pencil size={14} />Ändra mängd</button>}
        </div>
        {draft?.nr === p.nr && <form onSubmit={e => { e.preventDefault(); void submit('correct') }}>
          <div className="review-line">
            <label>Ny mängd <input autoFocus className="in num" disabled={busy} inputMode={p.whole ? 'numeric' : 'decimal'} required
              pattern={p.whole ? '[0-9]+([.,]0+)?' : '[0-9]+([.,][0-9]+)?'} title={p.whole ? 'Ange ett heltal' : undefined} value={draft.value}
              onChange={e => setDraft({ ...draft, value: e.target.value })} /> {p.unit}</label>
            <button className="btnp" disabled={!verified || conflict}>Spara</button>
            <button type="button" className="btn" disabled={busy} onClick={() => { setDraft(undefined); setError('') }}>Avbryt</button>
          </div>
          {verified && conflict && <div className="review-line">
            {Number(draft.value.replace(',', '.')) === p.q ? 'Din mängd finns redan i aktuell version.' : <>
              Version {review.number} har {show(p.q)} {p.unit}. Kontrollera ditt utkast innan du sparar.
              <button type="button" className="btn" onClick={() => { setDraft({ ...draft, revision: review.revision }); setError('') }}>
                Använd ny version</button>
            </>}
          </div>}
          {verified && review.approved && <p>En sparad ändring kräver nytt godkännande.</p>}
          {warning}
        </form>}
        {purchases.get(p.nr)?.map(i =>
          <p key={i.id}>Inköp · {i.name} · <span className="num">{show(i.q)} {i.unit}</span></p>)}
        {p.basis && <p>{p.basis}</p>}
        {p.quantityReason && <p>{p.quantityReason}</p>}
        {citations([...(p.qtyRefs ?? []), ...p.refs])}
      </article>)}
      {area === 'inkop' && (!review.products.length ? <p>Inga inköpsrader.</p> : review.products.map(i =>
        <article key={i.id}><div className="review-line"><strong>{i.name}</strong><strong className="num">{show(i.q)} {i.unit}</strong></div>
          <p>{i.id} · Post {i.posts.join(', ')}{i.enr && ' · E-nummer ' + i.enr}</p>{citations(i.refs)}
        </article>))}
      {area === 'krav' && <>
        {review.flags.map(f => <article key={f.id}><strong>{f.title}</strong><p>{f.desc}</p>{citations(f.refs)}</article>)}
        {review.krav.map(k => <article key={k.id}><strong>{k.id} · {k.text}</strong>
          <p>{k.posts?.length ? 'Post ' + k.posts.join(', ') : k.why || 'Utan post'}</p>{citations(k.refs)}</article>)}
        {review.checklist.map(c => <article key={c.id}><strong>{c.label}</strong> · {checkState[c.state]}
          {c.note && <p>{c.note}</p>}{citations(c.refs ?? [])}</article>)}
      </>}
      {area === 'underlag' && citations(review.sources)}
      {area === 'historik' && (!review.history.length ? <p>Inga sparade ändringar.</p> : review.history.toReversed().map(e =>
        <article key={e.seq}><strong>{e.nr ? `Post ${e.nr} · ${show(e.before)} → ${show(e.quantity)}` : 'Godkänd'}</strong>
          <p>Version {e.number} · {e.who} · {new Date(e.at).toLocaleString('sv-SE')}</p></article>))}
    </section>
  </main>
}

function FinalSource({ source, url, attempt }: { source: Source; url: string; attempt: string }) {
  const [open, setOpen] = useState(false)
  const query = new URLSearchParams({ attempt, d: source.d, p: String(source.p) })
  return <div><Citation url={url + '/page?' + query} version={attempt} source={source} open={open} toggle={() => setOpen(!open)} /></div>
}
