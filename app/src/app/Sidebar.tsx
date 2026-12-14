// Owner: U1. Left navigation: brand, main nav, recent projects and the open project's tabs.
import type { CSSProperties } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { Building2, FilePlus, FileText, LogOut, PanelLeft } from 'lucide-react'
import { StatusGlyph } from '../ui/StatusGlyph'
import { useStore } from '../state/store'
import { useReadings } from './readings'
import { useNarrow } from './ui'
import { PHASE, phaseOf } from './reading'
import { useBundles } from './data'
import { projectTabs, where } from './nav'
import type { ProjectId } from '../types/bundle'
import { EstimIcon, EstimWordmark } from '../ui/Brand'
import { SHOW, homePath, screenShown } from '../lib/truth'
import { logOut, useMe } from './me'
import { toast } from '../export/download'

const SW = 1.6

export default function Sidebar() {
  const nav = useNavigate()
  const loc = useLocation()
  const w = where(loc.pathname)
  const added = useStore((s) => s.added)
  const readings = useReadings((s) => s.list)
  const sending = useReadings((s) => s.sending)
  const collapsed = useStore((s) => s.ui.sidebarCollapsed)
  const setUi = useStore((s) => s.setUi)
  const bundles = useBundles(added)
  const narrow = useNarrow()
  const full = !collapsed && !narrow
  const openId = w.kind === 'project' ? w.id : null

  const item = (on: boolean): CSSProperties => ({
    display: 'flex', alignItems: 'center', gap: 10, width: '100%', height: 40, borderRadius: 999, fontSize: 14.5, whiteSpace: 'nowrap', flex: 'none',
    padding: full ? '0 12px' : 0, justifyContent: full ? 'flex-start' : 'center',
    background: on ? 'var(--primary)' : undefined, color: on ? '#fff' : 'var(--ink-2)', transition: 'background .12s',
  })
  const newProject = () => nav('/nytt')
  const onNew = w.kind === 'upload'
  const waiting = [...Object.entries(sending).map(([id, s]) => ({ id, name: s.name, short: PHASE[s.failed === null ? 'uploading' : 'upload-failed'].short })),
    ...readings.filter((r) => !sending[r.id]).map((r) => ({ id: r.id, name: r.name, short: PHASE[phaseOf(r.reading)].short }))]

  return (
    <nav aria-label="Huvudmeny" className="tabs" style={{
      flex: `0 0 ${full ? 256 : 76}px`, width: full ? 256 : 76, background: '#fff', borderRight: '1px solid var(--border)',
      padding: '22px 14px', display: 'flex', flexDirection: 'column', gap: 2, transition: 'width .15s, flex-basis .15s',
      position: 'sticky', top: 0, height: '100vh', overflowY: 'auto', overflowX: 'hidden',
    }}>
      <div style={{ display: 'flex', flexDirection: full ? 'row' : 'column', alignItems: 'center', gap: full ? 0 : 12, justifyContent: full ? 'space-between' : 'center', padding: '4px 4px 16px', flex: 'none' }}>
        {full ? (
          <button className="b" onClick={() => nav(homePath())} aria-label="Till startsidan" style={{ flex: 1, minWidth: 0, padding: '2px 6px', textAlign: 'left' }}>
            {SHOW.firm
              ? <img src="/brand/stadium-el.png" alt="Stadium EL" width={120} height={17} style={{ display: 'block', width: 120, height: 'auto' }} />
              : <EstimWordmark height={22} />}
          </button>
        ) : (
          <button className="b" onClick={() => nav(homePath())} aria-label="Till startsidan" style={{ width: 32, height: 32, borderRadius: 9, background: '#F3F2EF', color: 'var(--ink)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, fontWeight: 500, flex: 'none' }}>{SHOW.firm ? 'SE' : <EstimIcon size={20} />}</button>
        )}
        <button className="ib" onClick={() => setUi({ sidebarCollapsed: !collapsed })} aria-label={full ? 'Fäll ihop sidomenyn' : 'Fäll ut sidomenyn'} title={full ? 'Fäll ihop sidomenyn' : 'Fäll ut sidomenyn'}
          style={{ width: 32, height: 32, background: 'transparent', color: 'var(--ink-2)' }}>
          <PanelLeft size={18} strokeWidth={SW} />
        </button>
      </div>

      {screenShown('group') && (
        <button className="b" data-testid="nav-koncern" onClick={() => nav('/koncern')} aria-label="Koncernöversikt" aria-current={w.kind === 'group' ? 'page' : undefined} style={item(w.kind === 'group')} title={full ? undefined : 'Koncernöversikt'}>
          <Building2 size={17} strokeWidth={SW} />{full && <span style={{ flex: 1 }}>Koncernöversikt</span>}
        </button>
      )}
      <button className="b" data-testid="nav-projekt" onClick={() => nav('/projekt')} aria-label="Aktiva projekt" aria-current={w.kind === 'list' ? 'page' : undefined} style={item(w.kind === 'list')} title={full ? undefined : 'Aktiva projekt'}>
        <FileText size={17} strokeWidth={SW} />
        {full && <><span style={{ flex: 1 }}>Aktiva projekt</span><span className="num" style={{ fontSize: 12.5, color: w.kind === 'list' ? 'rgba(255,255,255,.75)' : 'var(--ink-2)' }}>{added.length + waiting.length}</span></>}
      </button>
      {screenShown('upload') && (
        <button className="b" data-testid="nav-new" onClick={newProject} aria-label="Nytt projekt" aria-current={onNew ? 'page' : undefined} style={item(onNew)} title={full ? undefined : 'Nytt projekt'}>
          <FilePlus size={17} strokeWidth={SW} />{full && <span style={{ flex: 1 }}>Nytt projekt</span>}
        </button>
      )}

      {full && (added.length > 0 || waiting.length > 0) && (
        <>
          <div style={{ height: 1, background: 'var(--head)', margin: '12px 10px 0', flex: 'none' }} />
          <div style={{ padding: '14px 12px 6px', fontSize: 13, color: 'var(--ink-2)', flex: 'none' }}>Senaste projekt</div>
          {waiting.map((q) => {
            const open = openId === q.id
            return (
              <button key={q.id} className={open ? 'b' : 'b hov'} data-testid={`nav-project-${q.id}`} onClick={() => nav(`/p/${q.id}/oversikt`)} aria-current={open ? 'true' : undefined}
                style={{ display: 'flex', alignItems: 'center', gap: 10, width: '100%', minHeight: 46, padding: '4px 12px', borderRadius: 14, color: 'var(--ink)', flex: 'none' }}>
                <span style={{ flex: 1, minWidth: 0 }}>
                  <span className="ell" style={{ display: 'block', fontSize: 14, fontWeight: open ? 500 : 400 }}>{q.name}</span>
                  <span style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--ink-2)', marginTop: 1 }}><StatusGlyph kind="ring" size={9} />{q.short}</span>
                </span>
              </button>
            )
          })}
          {added.map((id) => {
            const b = bundles[id]
            const open = openId === id
            return (
              <div key={id} style={{ flex: 'none' }}>
                <button className={open ? 'b' : 'b hov'} data-testid={`nav-project-${id}`} onClick={() => nav(`/p/${id}/oversikt`)} aria-current={open ? 'true' : undefined}
                  style={{ display: 'flex', alignItems: 'center', width: '100%', minHeight: 46, padding: '4px 12px', borderRadius: 14, color: 'var(--ink)' }}>
                  <span style={{ flex: 1, minWidth: 0 }}>
                    {b ? <>
                      <span className="ell" style={{ display: 'block', fontSize: 14, fontWeight: open ? 500 : 400 }}>{b.meta.name}</span>
                      <span className="ell" style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)', marginTop: 1 }}>{b.meta.client}</span>
                    </> : <SkelLines />}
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

/** The person logged in to the backend, and log-out. */
function Person({ full }: { full: boolean }) {
  const me = useMe((s) => s.me)
  if (!me) return null
  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: full ? 'space-between' : 'center', gap: 8, padding: full ? '12px 12px 0' : '12px 0 0', borderTop: '1px solid var(--head)', flex: 'none' }}>
      {full && <span data-testid="me" className="ell" title={me.email} style={{ fontSize: 14, color: 'var(--ink)' }}>{me.email}</span>}
      <button className={full ? 'b' : 'ib'} data-testid="log-out" onClick={() => void logOut().then((out) => out || toast('Det gick inte att logga ut. Försök igen.'))} aria-label="Logga ut" title={full ? undefined : `Logga ut ${me.email}`}
        style={full ? { fontSize: 13.5, color: 'var(--ink-2)', textDecoration: 'underline', textUnderlineOffset: 3, flex: 'none' } : { width: 32, height: 32, background: 'transparent', color: 'var(--ink-2)' }}>
        {full ? 'Logga ut' : <LogOut size={17} strokeWidth={SW} />}
      </button>
    </div>
  )
}

function ProjectNav({ id }: { id: ProjectId }) {
  const nav = useNavigate()
  const loc = useLocation()
  const w = where(loc.pathname)
  const bundles = useBundles([id])
  const tabs = projectTabs(bundles[id] ?? null)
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

function SkelLines() {
  return (
    <span style={{ display: 'block' }}>
      <span style={{ display: 'block', height: 11, width: '72%', borderRadius: 6, background: 'var(--chip)' }} />
      <span style={{ display: 'block', height: 9, width: '48%', borderRadius: 6, background: 'var(--chip)', marginTop: 7 }} />
    </span>
  )
}
