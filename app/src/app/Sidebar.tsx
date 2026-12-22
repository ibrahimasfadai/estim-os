// Owner: U1. Left navigation: brand, main nav, recent projects and the open project's tabs.
import { useState, type CSSProperties } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { Building2, FilePlus, FileText, LogOut, PanelLeft } from 'lucide-react'
import { StatusGlyph } from '../ui/StatusGlyph'
import { useStore } from '../state/store'
import { doneRun, opened, useReadings } from './readings'
import { useNarrow } from './ui'
import { PHASE, phaseOf, uploadPhase } from './reading'
import { UPLOAD_STEP, bidStatus, live, readingStep, type Step } from './bid'
import { privateSession } from '../projects'
import { useBundles } from './data'
import { projectPath, projectTabs, where } from './nav'
import type { ProjectId } from '../types/bundle'
import { EstimIcon, EstimWordmark } from '../ui/Brand'
import { screenShown } from '../lib/truth'
import { logOut, unsaved, useCanUpload, useMe } from './me'
import { toast } from '../export/download'
import { Confirm } from '../ui/Confirm'

const SW = 1.6

export default function Sidebar() {
  const nav = useNavigate()
  const loc = useLocation()
  const w = where(loc.pathname)
  const added = useStore((s) => s.added)
  const canUpload = useCanUpload()
  const readings = useReadings((s) => s.list)
  const names = useReadings((s) => s.names)
  const bolag = useReadings((s) => s.bolag)
  const loaded = useReadings((s) => s.loaded)
  const sending = useReadings((s) => s.sending)
  const unsent = useReadings((s) => s.unsent)
  const bids = useReadings((s) => s.bids)
  const collapsed = useStore((s) => s.ui.sidebarCollapsed)
  const setUi = useStore((s) => s.setUi)
  const bundles = useBundles(added)
  const narrow = useNarrow()
  const full = !collapsed && !narrow
  const openId = w.kind === 'project' ? w.id : null

  const item = (on: boolean): CSSProperties => ({
    display: 'flex', alignItems: 'center', gap: 10, width: '100%', height: 40, borderRadius: 999, fontSize: 14.5, whiteSpace: 'nowrap', flex: 'none',
    padding: full ? '0 10px' : 0, justifyContent: full ? 'flex-start' : 'center',
    background: on ? 'var(--primary)' : undefined, color: on ? '#fff' : 'var(--ink-2)', transition: 'background .12s',
  })
  const row: CSSProperties = { display: 'flex', alignItems: 'center', width: '100%', minHeight: 40, padding: '0 10px', borderRadius: 999, color: 'var(--ink)', flex: 'none' }
  const newProject = () => nav('/nytt')
  const onNew = w.kind === 'upload'
  const priv = privateSession()
  // In private mode the grey line of a tender with no result is its Nästa steg (D18 a, D28 a), and the count is of the
  // tenders still Ny or Räknas.
  type Waiting = { id: string; name: string; short?: string; step?: Step | null; upload?: 'open'; live: boolean }
  const waiting: Waiting[] = [...unsent.map((u) => ({ id: u.id, name: u.name, step: UPLOAD_STEP, upload: u.upload, live: true })),
    ...Object.entries(sending).map(([id, s]) => ({ id, name: s.name, short: PHASE[uploadPhase(s.failed)].short, live: true })),
    ...readings.filter((r) => !sending[r.id]).map((r) => {
      const phase = phaseOf(r.reading)
      return { id: r.id, name: r.name, ...(priv ? { step: readingStep(phase, r.id === openId || opened(r.id, r.run_id)) } : { short: PHASE[phase].short }), live: live(bidStatus(bids[r.id], phase === 'done')) }
    })]
  const count = priv ? waiting.filter((q) => q.live).length + added.filter((id) => live(bidStatus(bids[id], true))).length : added.length + waiting.length

  return (
    <nav aria-label="Huvudmeny" className="tabs" style={{
      flex: `0 0 ${full ? 256 : 76}px`, width: full ? 256 : 76, background: '#fff', borderRight: '1px solid var(--border)',
      padding: '22px 14px', display: 'flex', flexDirection: 'column', gap: 2, transition: 'width .15s, flex-basis .15s',
      position: 'sticky', top: 0, height: '100vh', overflowY: 'auto', overflowX: 'hidden',
    }}>
      <div style={{ display: 'flex', flexDirection: full ? 'row' : 'column', alignItems: 'center', gap: full ? 0 : 12, justifyContent: full ? 'space-between' : 'center', padding: '4px 4px 16px', flex: 'none' }}>
        {full ? (
          <button className="b" onClick={() => nav('/')} aria-label="Till startsidan" style={{ flex: 1, minWidth: 0, padding: '2px 6px', textAlign: 'left' }}>
            <EstimWordmark height={22} />
          </button>
        ) : (
          <button className="b" onClick={() => nav('/')} aria-label="Till startsidan" style={{ width: 32, height: 32, borderRadius: 9, background: '#F3F2EF', display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}><EstimIcon size={20} /></button>
        )}
        <button className="ib" onClick={() => setUi({ sidebarCollapsed: !collapsed })} aria-label={full ? 'Fäll ihop sidomenyn' : 'Fäll ut sidomenyn'} title={full ? 'Fäll ihop sidomenyn' : 'Fäll ut sidomenyn'}
          style={{ width: 32, height: 32, background: 'transparent', color: 'var(--ink-2)' }}>
          <PanelLeft size={18} strokeWidth={SW} />
        </button>
      </div>
      <div style={{ height: 14, flex: 'none' }} />

      {screenShown('group') && (
        <button className="b" data-testid="nav-koncern" onClick={() => nav('/koncern')} aria-label="Koncernöversikt" aria-current={w.kind === 'group' ? 'page' : undefined} style={item(w.kind === 'group')} title={full ? undefined : 'Koncernöversikt'}>
          <Building2 size={17} strokeWidth={SW} />{full && <span style={{ flex: 1 }}>Koncernöversikt</span>}
        </button>
      )}
      <button className="b" data-testid="nav-projekt" onClick={() => nav('/projekt')} aria-label="Förfrågningar" aria-current={w.kind === 'list' ? 'page' : undefined} style={item(w.kind === 'list')} title={full ? undefined : 'Förfrågningar'}>
        <FileText size={17} strokeWidth={SW} />
        {full && <><span style={{ flex: 1 }}>Förfrågningar</span>{loaded && <span className="num" style={{ fontSize: 12, color: w.kind === 'list' ? 'rgba(255,255,255,.75)' : 'var(--ink-2)' }}>{count}</span>}</>}
      </button>
      {canUpload && (
        <button className="b" data-testid="nav-new" onClick={newProject} aria-label="Nytt projekt" aria-current={onNew ? 'page' : undefined} style={item(onNew)} title={full ? undefined : 'Nytt projekt'}>
          <FilePlus size={17} strokeWidth={SW} />{full && <span style={{ flex: 1 }}>Nytt projekt</span>}
        </button>
      )}

      {full && <div style={{ height: 1, background: 'var(--head)', margin: '12px 10px 0', flex: 'none' }} />}
      {full && (added.length > 0 || waiting.length > 0) && (
        <>
          <div style={{ padding: '14px 10px 6px', fontSize: 13, color: 'var(--ink-2)', flex: 'none' }}>Senaste projekt</div>
          {waiting.map((q) => {
            // an open tender with no result is a dark pill (map §1.1)
            const open = openId === q.id
            return (
              <button key={q.id} className={open ? 'b' : 'b hov'} data-testid={`nav-project-${q.id}`} onClick={() => nav(projectPath(q))} aria-current={open ? 'true' : undefined}
                style={open ? { ...row, background: 'var(--primary)', color: '#fff' } : row}>
                <span style={{ flex: 1, minWidth: 0 }}>
                  <span className="ell" style={{ display: 'block', fontSize: 13.5 }}>{q.name}</span>
                  <span className="ell" style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 11.5, color: open ? 'rgba(255,255,255,.75)' : 'var(--ink-2)' }}>
                    {q.step ? <span aria-hidden style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: q.step.color }} /> : q.short && <StatusGlyph kind="ring" size={9} />}
                    {[q.step?.text ?? q.short, bolag[q.id]].filter(Boolean).join(' · ')}
                  </span>
                </span>
              </button>
            )
          })}
          {added.map((id) => {
            const b = bundles[id]
            const open = openId === id
            return (
              <div key={id} style={{ flex: 'none' }}>
                <button className={open ? 'b' : 'b hov'} data-testid={`nav-project-${id}`} onClick={() => nav(projectPath({ id }))} aria-current={open ? 'true' : undefined} style={row}>
                  <span style={{ flex: 1, minWidth: 0 }}>
                    <span className="ell" style={{ display: 'block', fontSize: 13.5, fontWeight: open ? 500 : 400 }}>{names[id] || b?.meta.name}</span>
                    <span className="ell" style={{ display: 'block', fontSize: 11.5, color: 'var(--ink-2)' }}>{[b?.meta.client, bolag[id]].filter(Boolean).join(' · ')}</span>
                  </span>
                </button>
                {open && <ProjectNav id={id} />}
              </div>
            )
          })}
        </>
      )}
      <div style={{ marginTop: 'auto' }} />
      <Person full={full} />
    </nav>
  )
}

/** The person logged in to the backend, and log-out, which asks first when changes would be lost. */
function Person({ full }: { full: boolean }) {
  const me = useMe((s) => s.me)
  const [lost, setLost] = useState(0)
  if (!me) return null
  const out = () => void logOut().then((done) => done || toast('Du är fortfarande inloggad.'))
  const ask = () => void unsaved().then((n) => (n ? setLost(n) : out()))
  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: full ? 'space-between' : 'center', gap: 10, marginTop: 14, padding: full ? '6px 10px' : '6px 0', flex: 'none' }}>
      {full && <span data-testid="me" className="ell" title={me.email} style={{ fontSize: 13.5, color: 'var(--ink)' }}>{me.email}</span>}
      <button className={full ? 'b' : 'ib'} data-testid="log-out" onClick={ask} aria-label="Logga ut"
        style={full ? { fontSize: 13, color: 'var(--ink-2)', textDecoration: 'underline', textUnderlineOffset: 3, flex: 'none' } : { width: 32, height: 32, background: 'transparent', color: 'var(--ink-2)' }}>
        {full ? 'Logga ut' : <LogOut size={17} strokeWidth={SW} />}
      </button>
      {lost > 0 && (
        <Confirm Icon={LogOut} title="Logga ut?" body={lost === 1 ? '1 ändring är inte sparad.' : `${lost} ändringar är inte sparade.`} act="Logga ut"
          onCancel={() => setLost(0)} onConfirm={() => { setLost(0); out() }} />
      )}
    </div>
  )
}

function ProjectNav({ id }: { id: ProjectId }) {
  const nav = useNavigate()
  const loc = useLocation()
  const w = where(loc.pathname)
  const delivered = useReadings((s) => !!doneRun(s, id))
  const tabs = projectTabs(delivered)
  const cur = w.kind === 'project' ? w.tab : ''
  return (
    <div role="navigation" aria-label="Projektets delar" style={{ display: 'flex', flexDirection: 'column', gap: 2, margin: '4px 0 10px' }}>
      {tabs.map((t, j) => {
        const on = cur === t.key
        return (
          <button key={t.key} className={on ? 'b' : 'b hov'} data-testid={`ptab-${t.key}`} onClick={() => nav(`/p/${id}/${t.key}`)} aria-current={on ? 'page' : undefined}
            style={{
              display: 'flex', alignItems: 'center', gap: 10, width: '100%', height: 38, borderRadius: 999, fontSize: 14.5, whiteSpace: 'nowrap',
              padding: '0 12px 0 24px', marginTop: t.key === 'installningar' ? 8 : 0,
              animation: 'pnavIn .32s ease both', animationDelay: `${j * 45}ms`,
              background: on ? 'var(--primary)' : undefined, color: on ? '#fff' : 'var(--ink-2)',
            }}>
            <t.Icon size={16} strokeWidth={SW} style={{ flex: 'none' }} /><span className="ell">{t.label}</span>
          </button>
        )
      })}
    </div>
  )
}
