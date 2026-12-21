// Owner: U1. Aktiva projekt: hours, status and deadline per project, and first the projects being read or stopped.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { Trash2, X } from 'lucide-react'
import { StatusGlyph } from '../ui/StatusGlyph'
import { useStore } from '../state/store'
import { useBundles, useSymCounts, calcOf } from '../app/data'
import { refreshProjects, useReadings } from '../app/readings'
import { useCanUpload } from '../app/me'
import { PHASE, pending, phaseOf } from '../app/reading'
import { API, deleteProject, forgetLoaded, loadBundle } from '../projects'
import { dropProject, serverState } from '../state/sync'
import { useNarrow } from '../app/ui'
import { fmtDate, fmtH, sameName } from '../lib/format'
import type { ProjectBundle, ProjectId } from '../types/bundle'
import { kravOpen, leftOutNote, noOpenText, statusOf } from '../lib/truth'

const GRID = 'minmax(220px,2.2fr) minmax(150px,1.3fr) 140px 170px 110px 140px 36px'

/** What is left to complete before the tender: missing documents, conflicts and krav without a post. */
const openItems = (b: ProjectBundle) => b.flags.filter((f) => f.kind === 'saknas' || f.kind === 'motstrid').length + b.krav.filter((k) => kravOpen(k)).length

export default function ProjectList() {
  const nav = useNavigate()
  const narrow = useNarrow() // the table is wider than a phone: a reading's state goes under its name
  const added = useStore((s) => s.added)
  const readings = useReadings((s) => s.list)
  const unsent = useReadings((s) => s.unsent)
  const canUpload = useCanUpload()
  const loaded = useReadings((s) => s.loaded)
  const names = useReadings((s) => s.names)
  const removable = useReadings((s) => s.removable)
  const proj = useStore((s) => s.proj)
  const removeProject = useStore((s) => s.removeProject)
  const bundles = useBundles(added)
  const sym = useSymCounts(added)
  const [ask, setAsk] = useState<{ id: string; name: string } | null>(null)
  const [typed, setTyped] = useState('')
  const [why, setWhy] = useState('')
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')

  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(''), 4000); return () => clearTimeout(t) }, [toast])
  // a reading may have ended or begun in another tab since the list was read
  useEffect(() => { if (API) refreshProjects().catch(() => {}) }, [])

  // On a fresh login the bundle alone omits the estimator's saved quantities and times.
  useEffect(() => {
    if (!API) return
    let live = true
    for (const id of added) {
      if (useStore.getState().proj[id]) continue
      void loadBundle(id).then(() => serverState(id)).then((state) => {
        const store = useStore.getState()
        if (live && state && !store.proj[id]) store.setServer(id, state)
      }).catch(() => {})
    }
    return () => { live = false }
  }, [added])

  const askDelete = (id: string, name: string) => { setAsk({ id, name }); setTyped(''); setWhy('') }
  const named = !!ask && sameName(typed, ask.name)
  const confirmDelete = async () => {
    if (!ask || !named || busy) return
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
    setToast(`${ask.name} är borttaget.`)
    setAsk(null)
  }
  // with the backend only a project the app uploaded is removed; without it, a project is removed from this browser
  const trash = (id: string, name: string, can: boolean) => API && !can ? <span /> : (
    <button className={narrow ? 'ib' : 'ib hov-show'} data-testid={`delete-${id}`} aria-label={`Ta bort ${name}`} title="Ta bort projekt"
      onClick={(e) => { e.stopPropagation(); askDelete(id, name) }}
      style={{ width: 32, height: 32, background: 'transparent', color: 'var(--ink-2)' }}>
      <Trash2 size={15} strokeWidth={1.6} />
    </button>
  )

  // until the API's list is read, an estimator with projects would see the first visit's text
  const empty = loaded && added.length === 0 && readings.length === 0 && unsent.length === 0
  const head = { fontSize: 12.5, fontWeight: 500, color: 'var(--ink-2)' } as const

  return (
    <div style={{ padding: '22px 28px 64px', width: '100%' }}>
      <div className="card" style={{ overflow: 'hidden' }}>
        {!empty && (
          <div style={{ display: 'grid', gridTemplateColumns: GRID, gap: 20, alignItems: 'center', padding: '12px 22px', borderBottom: '1px solid var(--head)' }}>
            <span style={head}>Projekt</span><span style={head}>Kund</span><span style={head}>Status</span><span style={head}>Komplettera</span>
            <span style={{ ...head, textAlign: 'right' }}>Beräknat</span><span style={head}>Sista anbudsdag</span><span />
          </div>
        )}
        {unsent.map((u) => {
          const open = () => nav(`/nytt/${u.id}`)
          return (
            <div key={u.id} data-testid={`list-row-${u.id}`} className="hov" onClick={open} role="link" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') open() }}
              style={{ display: 'grid', gridTemplateColumns: GRID, gap: 20, alignItems: 'center', padding: '15px 22px', borderBottom: '1px solid var(--row)', cursor: 'pointer' }}>
              <span className="ell" style={{ fontSize: 15, fontWeight: 500 }}>{u.name}</span>
              <span />
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 14, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}><StatusGlyph kind="ring" />Ny</span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 14, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}><span style={{ width: 7, height: 7, borderRadius: '50%', background: 'var(--faint)', flex: 'none' }} />Ladda upp underlaget</span>
              <span /><span /><span />
            </div>
          )
        })}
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
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 14, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}><StatusGlyph kind={pending(phase) ? 'ring-dark' : 'ring'} />{PHASE[phase].short}</span>
              <span /><span /><span />{trash(r.id, r.name, r.removable)}
            </div>
          )
        })}
        {added.map((id) => {
          const b = bundles[id]
          const c = b && sym[id] && (!API || proj[id]) ? calcOf(b, proj[id], sym[id]) : null
          const note = b && c ? leftOutNote(b, c) : null
          const open = () => nav(`/p/${id}/oversikt`)
          return (
            <div key={id} data-testid={`list-row-${id}`} className="hov" onClick={open} role="link" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') open() }}
              style={{ display: 'grid', gridTemplateColumns: GRID, gap: 20, alignItems: 'center', padding: '15px 22px', borderBottom: '1px solid var(--row)', cursor: 'pointer' }}>
              {b ? <>
                <span style={{ minWidth: 0 }}>
                  <span className="ell" style={{ display: 'block', fontSize: 15, fontWeight: 500 }}>{names[id] || b.meta.name}</span>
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
              {b ? trash(id, names[id] || b.meta.name || id, !!removable[id]) : <span />}
            </div>
          )
        })}
        {empty && (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 20, padding: '48px 22px', textAlign: 'center' }}>
            <p style={{ margin: 0, maxWidth: 520, fontSize: 15, lineHeight: 1.55, color: 'var(--ink)', textWrap: 'balance' }}>
              Estim läser förfrågningsunderlaget och gör ett utkast till kalkylen. Varje post visar sin källa i underlaget,
              eller att den är en egen bedömning.
            </p>
            {canUpload && <button className="btnp" onClick={() => nav('/nytt')}>Ladda upp ett underlag</button>}
          </div>
        )}
      </div>

      {ask && (
        <div onClick={() => setAsk(null)} style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(23,22,43,.28)', backdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', animation: 'fadeIn .15s ease both' }}>
          <form role="alertdialog" aria-modal="true" aria-labelledby="del-title" aria-describedby="del-what" data-testid="delete-dialog" onClick={(e) => e.stopPropagation()}
            onSubmit={(e) => { e.preventDefault(); void confirmDelete() }}
            style={{ width: 'min(440px, calc(100vw - 32px))', background: '#fff', borderRadius: 18, padding: 26, boxShadow: '0 24px 64px rgba(16,24,40,.22)' }}>
            <span style={{ width: 36, height: 36, borderRadius: '50%', background: 'var(--danger-bg)', color: 'var(--danger)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Trash2 size={17} strokeWidth={1.6} /></span>
            <h2 id="del-title" style={{ margin: '14px 0 0', fontSize: 17, fontWeight: 500, overflowWrap: 'anywhere' }}>Ta bort {ask.name}?</h2>
            <p id="del-what" data-testid="delete-what" style={{ margin: '10px 0 0', fontSize: 14.5, lineHeight: 1.5 }}>Underlaget, resultatet och alla ändringar i projektet tas bort för gott. Det går inte att ångra.</p>
            {API && <p data-testid="delete-beyond" style={{ margin: '8px 0 0', fontSize: 13, lineHeight: 1.5, color: 'var(--ink-2)' }}>Läsningens kopior av filerna raderas 7 dagar efter att de skickades. En säkerhetskopia gjord före borttagningen har kvar ändringarna tills den själv raderas.</p>}
            <label style={{ display: 'block', margin: '16px 0 0', fontSize: 13.5, color: 'var(--ink-2)' }}>
              Skriv <b style={{ color: 'var(--ink)', fontWeight: 500, overflowWrap: 'anywhere' }}>{ask.name}</b> för att ta bort projektet
              <input className="in" data-testid="delete-name" aria-label="Projektets namn" value={typed} onChange={(e) => { setTyped(e.target.value); setWhy('') }} autoFocus autoComplete="off" spellCheck={false}
                style={{ display: 'block', width: '100%', boxSizing: 'border-box', marginTop: 6 }} />
            </label>
            {why && <p role="alert" data-testid="delete-why" style={{ margin: '10px 0 0', fontSize: 13.5, lineHeight: 1.5, color: 'var(--danger)' }}>{why}</p>}
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 20, flexWrap: 'wrap' }}>
              <button type="button" className="btn" onClick={() => setAsk(null)}>Avbryt</button>
              <button type="submit" className="b" data-testid="delete-confirm" disabled={!named || busy}
                style={{ height: 42, padding: '0 18px', borderRadius: 999, background: 'var(--danger)', color: '#fff', fontSize: 14.5, fontWeight: 500, opacity: named && !busy ? 1 : 0.45, cursor: named && !busy ? 'pointer' : 'not-allowed' }}>Ta bort projekt</button>
            </div>
          </form>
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
