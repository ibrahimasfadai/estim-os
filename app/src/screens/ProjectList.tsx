// Förfrågningar: every project, the ones being read or stopped first, each with its client, status, next step,
// amount and tender date. In private mode the status is the bid status, which the filter pills sort by (map §3, D18 a).
import { useEffect, useState, type KeyboardEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { Search, Trash2 } from 'lucide-react'
import { StatusGlyph } from '../ui/StatusGlyph'
import { Confirm } from '../ui/Confirm'
import { useStore } from '../state/store'
import { useBundles } from '../app/data'
import { opened, refreshProjects, useReadings } from '../app/readings'
import { PHASE, pending, phaseOf } from '../app/reading'
import { projectPath, type Openable } from '../app/nav'
import { toast } from '../export/download'
import { API, deleteProject, forgetLoaded, privateSession } from '../projects'
import { dropProject } from '../state/sync'
import { fmtDate } from '../lib/format'
import type { ProjectId } from '../types/bundle'
import { nextStep, statusOf } from '../lib/truth'
import { STATUS, TABS, amountOf, bidStatus, bidStep, inTab, live, readingStep, resultStep, type Bid, type BidStatus, type Step } from '../app/bid'
import { StatusDot } from '../app/Status'
import { useShellUi } from '../app/ui'

const ROW = { display: 'grid', gap: 18, alignItems: 'center', padding: '14px 22px', borderBottom: '1px solid var(--row)', cursor: 'pointer' } as const
type Facts = { place?: string; client?: string; deadline?: string }
const dot = (color: string) => <span style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: color }} />
const word = (s: BidStatus) => <><StatusDot s={s} /><span style={{ color: 'var(--ink)', fontSize: 13 }}>{STATUS[s].word}</span></>
const step = (s: Step | null) => s && <>{dot(s.color)}<span className="ell">{s.text}</span></>

export default function ProjectList() {
  const nav = useNavigate()
  const added = useStore((s) => s.added)
  const readings = useReadings((s) => s.list)
  const unsent = useReadings((s) => s.unsent)
  const loaded = useReadings((s) => s.loaded)
  const names = useReadings((s) => s.names)
  const removable = useReadings((s) => s.removable)
  const bolag = useReadings((s) => s.bolag)
  const bids = useReadings((s) => s.bids)
  const tab = useShellUi((s) => s.listTab)
  const setTab = useShellUi((s) => s.setListTab)
  const delivered = useReadings((s) => s.delivered)
  const removeProject = useStore((s) => s.removeProject)
  const bundles = useBundles(added)
  const [ask, setAsk] = useState<{ id: string; name: string } | null>(null)
  const [why, setWhy] = useState('')
  const [busy, setBusy] = useState(false)
  const [lq, setLq] = useState('')

  // a reading may have ended or begun in another tab since the list was read
  useEffect(() => { if (API) refreshProjects().catch(() => {}) }, [])

  const confirmDelete = async () => {
    if (!ask || busy) return
    const id = ask.id as ProjectId
    if (API) {
      setBusy(true)
      const status = await deleteProject(id)
      setBusy(false)
      if (status === 409) return setWhy('Projektet läses just nu. Avbryt läsningen först, sedan kan du ta bort det.')
      if (status !== 204 && status !== 404) return setWhy('Det gick inte att ta bort projektet. Försök igen.')
      dropProject(id)
      forgetLoaded(id)
      await refreshProjects().catch(() => {})
    }
    removeProject(id)
    toast(`${ask.name} är borttaget.`)
    setAsk(null)
  }
  // with the backend only a project the app uploaded is removed; without it, a project is removed from this browser
  const trash = (id: string, name: string, can: boolean) => API && !can ? <span /> : (
    <button className="ib" data-testid={`delete-${id}`} aria-label={`Ta bort ${name}`} title="Ta bort projekt"
      onClick={(e) => { e.stopPropagation(); setAsk({ id, name }); setWhy('') }}
      style={{ width: 32, height: 32, color: 'var(--ink-2)' }}>
      <Trash2 size={15} strokeWidth={1.6} />
    </button>
  )

  if (!loaded) return null
  const firms = Object.keys(bolag).length > 0
  const grid = { gridTemplateColumns: `minmax(170px,2fr) minmax(120px,1.2fr)${firms ? ' minmax(120px,1fr)' : ''} 112px 190px 120px 112px 32px` }
  const empty = added.length === 0 && readings.length === 0 && unsent.length === 0
  // the list search, live on name, client and address; it leaves the pills' counts as they are (map §3)
  const q = lq.trim().toLocaleLowerCase('sv')
  const hit = (...texts: (string | undefined)[]) => !q || texts.some((t) => t?.toLocaleLowerCase('sv').includes(q))
  const factsOf = (id: ProjectId) => delivered[id] ?? bundles[id]?.meta
  const nameOf = (id: ProjectId) => names[id] || bundles[id]?.meta.name || ''
  // private mode: each row's bid status, for the pills' counts and the rows the picked pill shows
  const priv = privateSession()
  const done = (r: (typeof readings)[number]) => phaseOf(r.reading) === 'done'
  const statuses: BidStatus[] = priv ? [...unsent.map(() => 'new' as const), ...readings.map((r) => bidStatus(bids[r.id], done(r))), ...added.map((id) => bidStatus(bids[id], true))] : []
  const inPill = (s: BidStatus) => !priv || inTab(tab, s)
  const shown = {
    unsent: unsent.filter((u) => inPill('new') && hit(u.name)),
    readings: readings.filter((r) => inPill(bidStatus(bids[r.id], done(r))) && hit(r.name)),
    added: added.filter((id) => inPill(bidStatus(bids[id], true)) && hit(nameOf(id), factsOf(id)?.client, factsOf(id)?.place)),
  }
  const none = !empty && !shown.unsent.length && !shown.readings.length && !shown.added.length
  const clear = () => { setLq(''); setTab('all') }
  const open = (to: string) => ({
    onClick: () => nav(to), role: 'link', tabIndex: 0, className: 'hov',
    onKeyDown: (e: KeyboardEvent) => { if (e.key === 'Enter') nav(to) },
  })

  // One row. A project being read has no facts yet, and a fact its result lacks shows its mark (map §3, §25); while a
  // finished project's result loads, its cells stay empty.
  const row = (p: Openable, name: string, facts: Facts | undefined, status: ReactNode, next: ReactNode, del: ReactNode, bid?: Bid | null) => (
    <div key={p.id} data-testid={`list-row-${p.id}`} {...open(projectPath(p))} style={{ ...ROW, ...grid }}>
      <span style={{ minWidth: 0 }}>
        <span className="ell" style={{ display: 'block', fontSize: 14, fontWeight: 500 }}>{name}</span>
        {facts && <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 3 }}>{facts.place || '[ADRESS]'}</span>}
      </span>
      <span className="ell" style={{ fontSize: 14 }}>{facts && (facts.client || '[KUND]')}</span>
      {firms && <span className="ell" style={{ fontSize: 14 }}>{bolag[p.id]}</span>}
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 14, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>{status}</span>
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--ink-2)', minWidth: 0 }}>{next}</span>
      <span className="num" style={{ fontSize: 14, textAlign: 'right' }}>{amountOf(bid)}</span>
      <span style={{ fontSize: 14, whiteSpace: 'nowrap' }}>{bid?.day && !live(bid.status) ? fmtDate(bid.day) : facts && ((facts.deadline && fmtDate(facts.deadline)) || '[DATUM]')}</span>
      {del}
    </div>
  )

  return (
    <div style={{ padding: '20px 28px 64px', width: '100%', display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        {priv && (
          <div role="tablist" aria-label="Filtrera på status" style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {TABS.map((t) => {
              const on = tab === t.key
              return (
                <button key={t.key} className="b" role="tab" aria-selected={on} data-testid={`tab-${t.key}`} onClick={() => setTab(t.key)}
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 8, height: 34, padding: '0 14px', borderRadius: 999, fontSize: 13, whiteSpace: 'nowrap', ...(on ? { background: 'var(--primary)', color: '#fff' } : { color: 'var(--ink-2)', boxShadow: 'inset 0 0 0 1px var(--border)' }) }}>
                  {t.label}<span className="num" style={{ fontSize: 12, color: on ? 'rgba(255,255,255,.7)' : '#9A99A3' }}>{statuses.filter((s) => inTab(t.key, s)).length}</span>
                </button>
              )
            })}
          </div>
        )}
        <label style={{ position: 'relative', display: 'flex', alignItems: 'center', width: 250, maxWidth: '100%', marginLeft: 'auto' }}>
          <Search size={15} strokeWidth={1.6} style={{ position: 'absolute', left: 14, color: 'var(--ink-2)', pointerEvents: 'none' }} />
          <input className="in" data-testid="list-search" value={lq} onChange={(e) => setLq(e.target.value)} placeholder="Sök projekt eller kund" aria-label="Sök projekt eller kund"
            style={{ width: '100%', height: 38, borderRadius: 999, paddingLeft: 38, fontSize: 14 }} />
        </label>
      </div>
      <div className="card" style={{ overflow: 'hidden' }}><div style={{ overflowX: 'auto' }}><div style={{ minWidth: firms ? 980 : 860 }}>
        <div style={{ ...grid, display: 'grid', gap: 18, alignItems: 'center', padding: '11px 22px', fontSize: 12, fontWeight: 500, color: 'var(--ink-2)', borderBottom: '1px solid var(--head)' }}>
          <span>Projekt</span><span>Kund</span>{firms && <span>Bolag</span>}<span>Status</span><span>Nästa steg</span>
          <span style={{ textAlign: 'right' }}>Belopp</span><span>Anbudsdag</span><span />
        </div>
        {shown.unsent.map((u) => row(u, u.name, {}, word('new'), <>{dot('var(--faint)')}<span className="ell">Ladda upp underlaget</span></>, <span />))}
        {shown.readings.map((r) => {
          const phase = phaseOf(r.reading)
          if (!priv) return row(r, r.name, {}, <><StatusGlyph kind={pending(phase) ? 'ring-dark' : 'ring'} />{PHASE[phase].short}</>, null, trash(r.id, r.name, r.removable))
          const bid = bids[r.id], s = bidStatus(bid, done(r))
          return row(r, r.name, {}, word(s), step(bid && !live(s) ? bidStep(bid) : readingStep(phase, opened(r.id, r.run_id))), trash(r.id, r.name, r.removable), bid)
        })}
        {shown.added.map((id) => {
          const b = bundles[id]
          const name = nameOf(id)
          const next = b && nextStep(b)
          const bid = bids[id], s = bidStatus(bid, true)
          return row({ id }, name, factsOf(id),
            priv ? word(s) : b && <><StatusGlyph kind={statusOf(b.meta) === 'Klar att skicka' ? 'check' : 'ring'} />{statusOf(b.meta)}</>,
            step(bid && !live(s) ? bidStep(bid) : resultStep(next, !priv || opened(id, delivered[id]?.run_id))),
            b ? trash(id, name || id, !!removable[id]) : <span />, bid)
        })}
        {empty && <div style={{ padding: '40px 22px', textAlign: 'center', fontSize: 14, color: 'var(--ink-2)' }}>Inga förfrågningar här ännu.</div>}
        {none && (
          <div data-testid={q ? 'list-no-match' : undefined} style={{ padding: '40px 22px', textAlign: 'center', fontSize: 14, color: 'var(--ink-2)' }}>
            {q ? 'Inget matchar sökningen.' : 'Inga förfrågningar här ännu.'}{' '}
            <button className="b" data-testid={q ? undefined : 'show-all'} onClick={clear} style={{ fontSize: 14, color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3 }}>{q ? 'Rensa sökningen' : 'Visa alla'}</button>
          </div>
        )}
      </div></div></div>

      {ask && (
        <Confirm Icon={Trash2} title={`Ta bort ${ask.name}?`} body="Projektet tas bort helt, med kalkyl, inläst underlag, kompletteringar och anteckningar. Det går inte att ångra."
          act="Ta bort projekt" busy={busy} why={why} onCancel={() => setAsk(null)} onConfirm={() => void confirmDelete()} />
      )}
    </div>
  )
}
