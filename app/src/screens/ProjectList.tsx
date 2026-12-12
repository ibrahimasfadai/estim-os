// Owner: U1. Aktiva projekt: hours, status and deadline per project, and first the projects being read or stopped.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { Trash2, X } from 'lucide-react'
import { StatusGlyph } from '../ui/StatusGlyph'
import { useStore } from '../state/store'
import { useBundles, useSymCounts, calcOf } from '../app/data'
import { refreshProjects, useReadings } from '../app/readings'
import { PHASE, phaseOf } from '../app/reading'
import { API } from '../projects'
import { useNarrow } from '../app/ui'
import { fmtDate, fmtH } from '../lib/format'
import type { ProjectBundle, ProjectId } from '../types/bundle'
import { kravOpen, leftOutNote, noOpenText, screenShown, statusOf } from '../lib/truth'

const GRID = 'minmax(220px,2.2fr) minmax(150px,1.3fr) 140px 170px 110px 140px 36px'

/** What is left to complete before the tender: missing documents, conflicts and krav without a post. */
const openItems = (b: ProjectBundle) => b.flags.filter((f) => f.kind === 'saknas' || f.kind === 'motstrid').length + b.krav.filter((k) => kravOpen(k)).length

export default function ProjectList() {
  const nav = useNavigate()
  const narrow = useNarrow() // the table is wider than a phone: a reading's state goes under its name
  const added = useStore((s) => s.added)
  const readings = useReadings((s) => s.list)
  const proj = useStore((s) => s.proj)
  const removeProject = useStore((s) => s.removeProject)
  const bundles = useBundles(added)
  const sym = useSymCounts(added)
  const [ask, setAsk] = useState<{ id: string; name: string } | null>(null)
  const [toast, setToast] = useState('')

  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(''), 4000); return () => clearTimeout(t) }, [toast])
  // a reading may have ended or begun in another tab since the list was read
  useEffect(() => { if (API) refreshProjects().catch(() => {}) }, [])

  const confirmDelete = () => {
    if (!ask) return
    removeProject(ask.id as ProjectId)
    setToast(`${ask.name} är borttaget.`)
    setAsk(null)
  }

  const empty = added.length === 0 && readings.length === 0
  const head = { fontSize: 12.5, fontWeight: 500, color: 'var(--ink-2)' } as const

  return (
    <div style={{ padding: '22px 28px 64px', width: '100%' }}>
      <div className="card" style={{ overflow: 'hidden' }}>
        <div style={{ display: 'grid', gridTemplateColumns: GRID, gap: 20, alignItems: 'center', padding: '12px 22px', borderBottom: '1px solid var(--head)' }}>
          <span style={head}>Projekt</span><span style={head}>Kund</span><span style={head}>Status</span><span style={head}>Komplettera</span>
          <span style={{ ...head, textAlign: 'right' }}>Beräknat</span><span style={head}>Sista anbudsdag</span><span />
        </div>
        {readings.map((r) => {
          const open = () => nav(`/p/${r.id}/oversikt`)
          const phase = phaseOf(r.reading)
          const date = fmtDate(r.addedAt.slice(0, 10), false)
          return (
            <div key={r.id} data-testid={`list-row-${r.id}`} className="hov" onClick={open} role="link" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') open() }}
              style={{ display: 'grid', gridTemplateColumns: GRID, gap: 20, alignItems: 'center', padding: '15px 22px', borderBottom: '1px solid var(--row)', cursor: 'pointer' }}>
              <span style={{ minWidth: 0 }}>
                <span className="ell" style={{ display: 'block', fontSize: 15, fontWeight: 500 }}>{r.name}</span>
                <span className="ell" style={{ display: 'block', fontSize: 13, color: 'var(--ink-2)', marginTop: 3 }}>{narrow ? `${PHASE[phase].short} · uppladdat ${date}` : `Uppladdat ${date}`}</span>
              </span>
              <span />
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 14, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}><StatusGlyph kind={phase === 'reading' ? 'ring-dark' : 'ring'} />{PHASE[phase].short}</span>
              <span /><span /><span /><span />
            </div>
          )
        })}
        {added.map((id) => {
          const b = bundles[id]
          const c = b && sym[id] ? calcOf(b, proj[id], sym[id]) : null
          const note = b && c ? leftOutNote(b, c) : null
          const open = () => nav(`/p/${id}/oversikt`)
          return (
            <div key={id} data-testid={`list-row-${id}`} className="hov" onClick={open} role="link" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') open() }}
              style={{ display: 'grid', gridTemplateColumns: GRID, gap: 20, alignItems: 'center', padding: '15px 22px', borderBottom: '1px solid var(--row)', cursor: 'pointer' }}>
              {b ? <>
                <span style={{ minWidth: 0 }}>
                  <span className="ell" style={{ display: 'block', fontSize: 15, fontWeight: 500 }}>{b.meta.name}</span>
                  <span className="ell" style={{ display: 'block', fontSize: 13, color: 'var(--ink-2)', marginTop: 3 }}>{b.meta.kind}{b.meta.place ? ` · ${b.meta.place}` : ''}</span>
                </span>
                <span className="ell" style={{ fontSize: 14.5 }}>{b.meta.client}</span>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 14, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
                  <StatusGlyph kind={statusOf(b.meta) === 'Klar att skicka' ? 'check' : 'ring'} />{statusOf(b.meta)}
                </span>
                <span className="num" style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 14, whiteSpace: 'nowrap' }}>
                  {openItems(b) ? <><StatusGlyph kind="x" />{openItems(b)} att komplettera</> : <><StatusGlyph kind="check" />{noOpenText()}</>}
                </span>
                <span className="num" style={{ fontSize: 15, textAlign: 'right' }}>
                  {c ? `${fmtH(c.total)} h` : <Skel w={56} />}
                  {note && <span data-testid={`list-note-${id}`} style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)', marginTop: 3, lineHeight: 1.35, whiteSpace: 'normal' }}>{note}</span>}
                </span>
                <span className="num" style={{ fontSize: 14.5, whiteSpace: 'nowrap' }}>{fmtDate(b.meta.deadline)}</span>
              </> : <><Skel w={200} /><Skel w={120} /><Skel w={90} /><Skel w={110} /><Skel w={56} right /><Skel w={80} /></>}
              <button className="ib hov-show" aria-label={`Ta bort ${b?.meta.name ?? ''}`} title="Ta bort projekt" onClick={(e) => { e.stopPropagation(); if (b) setAsk({ id, name: b.meta.name }) }}
                style={{ width: 32, height: 32, background: 'transparent', color: 'var(--ink-2)' }}>
                <Trash2 size={15} strokeWidth={1.6} />
              </button>
            </div>
          )
        })}
        {empty && (
          <div style={{ padding: '40px 22px', textAlign: 'center', fontSize: 14.5, color: 'var(--ink-2)' }}>
            Inga aktiva projekt.{screenShown('upload') && <> <button className="b" onClick={() => nav('/nytt')} style={{ color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3 }}>Starta ett nytt projekt</button></>}
          </div>
        )}
      </div>

      {ask && (
        <div onClick={() => setAsk(null)} style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(23,22,43,.28)', backdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', animation: 'fadeIn .15s ease both' }}>
          <div role="alertdialog" aria-modal="true" aria-labelledby="del-title" onClick={(e) => e.stopPropagation()} style={{ width: 420, background: '#fff', borderRadius: 18, padding: 26, boxShadow: '0 24px 64px rgba(16,24,40,.22)' }}>
            <span style={{ width: 36, height: 36, borderRadius: '50%', background: 'var(--danger-bg)', color: 'var(--danger)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Trash2 size={17} strokeWidth={1.6} /></span>
            <h2 id="del-title" style={{ margin: '14px 0 0', fontSize: 17, fontWeight: 500 }}>Ta bort {ask.name}?</h2>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 20 }}>
              <button className="btn" onClick={() => setAsk(null)} autoFocus>Avbryt</button>
              <button className="b" onClick={confirmDelete} style={{ height: 42, padding: '0 18px', borderRadius: 999, background: 'var(--danger)', color: '#fff', fontSize: 14.5, fontWeight: 500 }}>Ta bort projekt</button>
            </div>
          </div>
        </div>
      )}
      {toast && (
        <div role="status" style={{ position: 'fixed', left: '50%', bottom: 24, transform: 'translateX(-50%)', zIndex: 60, width: 'min(560px, calc(100% - 32px))', background: 'var(--ink)', color: '#fff', fontSize: 14, lineHeight: 1.5, borderRadius: 14, padding: '12px 14px 12px 18px', display: 'flex', alignItems: 'center', gap: 12, boxShadow: 'var(--sh-toast)', animation: 'fadeIn .2s ease both' }}>
          <span style={{ flex: 1 }}>{toast}</span>
          <button className="b" aria-label="Stäng" onClick={() => setToast('')} style={{ color: '#D4D4D8', display: 'flex' }}><X size={15} strokeWidth={1.6} /></button>
        </div>
      )}
    </div>
  )
}

function Skel({ w, right }: { w: number; right?: boolean }) {
  return <span aria-hidden style={{ display: 'block', width: w, height: 12, borderRadius: 6, background: 'var(--chip)', marginLeft: right ? 'auto' : undefined }} />
}
