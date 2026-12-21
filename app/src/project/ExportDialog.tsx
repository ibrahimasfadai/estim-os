// Owner: U1. Integration: Excel download and the systems the customer prices and buys in (reference design
// Main.dc.html 1307–1336, systems as in Hassan's screenshot of 8 Dec 2026). Nothing is really connected.
import { useEffect, useState } from 'react'
import { doneRun, useCanEdit, useReadings } from '../app/readings'
import { useStore } from '../state/store'
import { runExport } from '../export'
import { download, toast } from '../export/download'
import { api, runPath } from '../projects'
import { useProject } from './context'
import { useGoTab } from './tabs/parts/ov-shared'
import { SHOW, exportLabel } from '../lib/truth'

/** Wordmarks drawn as text, no image files for these two. */
const PpMark = () => (
  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11, color: '#17162B', letterSpacing: '-0.01em' }}>
    <svg width="12" height="14" viewBox="0 0 12 14" aria-hidden="true"><path d="M2 13V1h4.5a3.5 3.5 0 0 1 0 7H2" fill="none" stroke="#17162B" strokeWidth="2.2" /></svg>Projektportalen
  </span>
)
const SymMark = () => <span style={{ fontSize: 21, fontWeight: 500, color: '#4FB26B', letterSpacing: '-0.02em', lineHeight: 1 }}>symbrio</span>

const APPS = [
  { k: 'wik', name: 'Wikells Byggberäkningar', logo: '/brand/export/wik.png', ls: { height: 38, width: 38, objectFit: 'contain' } },
  { k: 'hvd', name: 'Hantverksdata', logo: '/brand/export/hvd.png', ls: { height: 'auto', width: 92, objectFit: 'contain' } },
  { k: 'pp', name: 'Projektportalen', mark: PpMark },
  { k: 'sym', name: 'Symbrio', mark: SymMark },
] as { k: string; name: string; logo?: string; ls?: React.CSSProperties; mark?: () => React.ReactNode }[]

function DownloadButton({ label, onClick, busy = false }: { label: string; onClick: () => void; busy?: boolean }) {
  return (
    <button className="btnp" data-testid="export-xlsx" onClick={onClick} disabled={busy} style={{ height: 36, padding: '0 14px', fontSize: 13, flex: 'none' }}>
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19h14" /></svg>{label}
    </button>
  )
}

/** A private reading's file comes from the server. The owner's download approves the version on screen; anyone else
 * downloads only a version the owner approved that nobody changed since. While a post lacks its quantity, the row
 * leads to Komplettera instead. */
function ReviewDownload({ onClose }: { onClose: () => void }) {
  const { id, review, reload, saved } = useProject()
  const run = useReadings((s) => doneRun(s, id))
  const goTab = useGoTab()
  const [busy, setBusy] = useState(false)
  const [got, setGot] = useState<string>()
  if (!review || !run) return null
  const left = review.blocked.length
  if (left) return (
    <button className="b num" data-testid="export-open" onClick={() => { onClose(); goTab('komplettera') }} style={{ flex: 'none', fontSize: 13, color: 'var(--ink-2)', padding: '0 4px' }}>{left} att åtgärda →</button>
  )
  if (review.role !== 'owner' && !review.approved) return null
  const file = `${review.name}.xlsx`
  const take = async () => {
    setBusy(true)
    try {
      // A quantity being saved makes a new version: the download approves the one that save answered.
      const { revision } = (await saved()) ?? review
      const r = await api(runPath(id, run) + '/review/export', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ revision }),
        signal: AbortSignal.timeout(30000),
      })
      if (r.status === 409) {
        await reload()
        toast('Kalkylen har ändrats.')
        return
      }
      if (!r.ok) throw new Error(`export ${r.status}`)
      download(await r.blob(), file)
      setGot(revision)
      void reload()
    } catch {
      toast(`${file} är inte nedladdad.`)
      await reload()
    } finally {
      setBusy(false)
    }
  }
  const done = got === review.revision || (review.role === 'owner' && review.approved)
  return <DownloadButton label={done ? 'Nedladdad' : 'Ladda ner'} busy={busy} onClick={() => void take()} />
}

export function ExportDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { id, b, calc, st, review } = useProject()
  const patch = useStore((s) => s.patch)
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])
  if (!useCanEdit(id) || !open) return null
  const ex = st.ex ?? {}
  const conn = ex.conn ?? {}, sent = ex.sent ?? {}
  const xlsx = async () => {
    await runExport('xlsx-calc', b, calc, st)
    patch(id, (s) => { s.ex = { ...s.ex, xl: true } })
  }
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 90, display: 'flex', justifyContent: 'center', alignItems: 'flex-start', padding: '9vh 16px 16px' }}>
      <button className="b" onClick={onClose} aria-label="Stäng export" tabIndex={-1} style={{ position: 'fixed', inset: 0, background: 'rgba(24,24,27,.34)', cursor: 'default', animation: 'fadeIn .14s ease both' }} />
      <div role="dialog" aria-modal="true" aria-label={exportLabel()} className="card" data-testid="export-dialog" style={{ position: 'relative', width: 'min(560px,100%)', maxHeight: '82vh', display: 'flex', flexDirection: 'column', overflow: 'hidden', boxShadow: '0 24px 64px rgba(16,24,40,.28)', animation: 'fadeIn .14s ease both' }}>
        <div style={{ display: 'flex', justifyContent: 'flex-end', padding: '12px 12px 0' }}>
          <button className="ib" onClick={onClose} aria-label="Stäng" style={{ width: 32, height: 32, flex: 'none', background: 'transparent' }}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </div>
        <div style={{ overflowY: 'auto', padding: '0 22px 20px' }}>
          <div className="lbl" style={{ margin: '2px 0 8px' }}>Ladda ner</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, padding: 14, border: '1px solid #EBEAE6', borderRadius: 14 }}>
            <span style={{ width: 40, height: 40, display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}><img src="/brand/export/excel.webp" alt="" style={{ display: 'block', width: 34, height: 'auto' }} /></span>
            <span style={{ flex: 1, minWidth: 0 }}><span style={{ display: 'block', fontSize: 14, fontWeight: 500, color: 'var(--ink)' }}>Kalkyl i Excel <span style={{ fontWeight: 400, color: 'var(--ink-2)' }}>.xlsx</span></span></span>
            {review ? <ReviewDownload onClose={onClose} /> : <DownloadButton label={ex.xl ? 'Nedladdad' : 'Ladda ner'} onClick={() => void xlsx()} />}
          </div>
          {SHOW.connectors && <>
          <div className="lbl" style={{ margin: '20px 0 8px' }}>Integrationer</div>
          <div style={{ border: '1px solid #EBEAE6', borderRadius: 14, overflow: 'hidden' }}>
            {APPS.map((a, i) => {
              const c = !!conn[a.k], sd = !!sent[a.k]
              const go = () => {
                if (!c) { patch(id, (s) => { s.ex = { ...s.ex, conn: { ...s.ex?.conn, [a.k]: true } } }); toast(`${a.name} är anslutet.`) }
                else { patch(id, (s) => { s.ex = { ...s.ex, sent: { ...s.ex?.sent, [a.k]: true } } }); toast(`Kalkylen är skickad till ${a.name}.`) }
              }
              return (
                <div key={a.k} data-testid={`export-app-${a.k}`} style={{ display: 'flex', alignItems: 'center', gap: 14, padding: '12px 14px', borderTop: i ? '1px solid #EBEAE6' : undefined }}>
                  <span style={{ width: 96, height: 40, display: 'flex', alignItems: 'center', justifyContent: 'flex-start', flex: 'none' }}>{a.mark ? <a.mark /> : <img src={a.logo} alt={a.name} style={{ display: 'block', ...a.ls }} />}</span>
                  <span style={{ flex: 1, minWidth: 0 }}>
                    <span style={{ display: 'block', fontSize: 14, fontWeight: 500, color: 'var(--ink)' }}>{a.name}</span>
                    <span style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2, lineHeight: 1.45 }}>
                      {c && <span style={{ width: 7, height: 7, borderRadius: '50%', background: '#5E8A70', flex: 'none' }} />}
                      {sd ? `Skickad. Öppna projektet i ${a.name.split(' ')[0]}.` : c ? 'Ansluten' : 'Inte ansluten'}
                    </span>
                  </span>
                  <button className={c ? 'btnp' : 'btn'} onClick={go} style={{ height: 34, padding: '0 14px', fontSize: 13, flex: 'none' }}>{sd ? 'Skicka igen' : c ? 'Skicka' : 'Anslut'}</button>
                </div>
              )
            })}
          </div>
          </>}
        </div>
      </div>
    </div>
  )
}
