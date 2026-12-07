// Owner: U1. "Exportera projektet" (reference design Main.dc.html 1307–1336, logic 3011–3020).
import { useEffect } from 'react'
import { useStore } from '../state/store'
import { runExport } from '../export'
import { toast } from '../export/download'
import { useProject } from './context'

const APPS = [
  { k: 'wik', name: 'Wikells Byggberäkningar', logo: '/brand/export/wik.png', ls: { height: 38, width: 38, objectFit: 'contain' } },
  { k: 'hvd', name: 'Hantverksdata', logo: '/brand/export/hvd.png', ls: { height: 'auto', width: 92, objectFit: 'contain' } },
  { k: 'byg', name: 'Bygglet', logo: '/brand/export/byg.webp', ls: { height: 'auto', width: 88, objectFit: 'contain' } },
] as const

export function ExportDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { id, b, calc, st } = useProject()
  const patch = useStore((s) => s.patch)
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])
  if (!open) return null
  const ex = st.ex ?? {}
  const conn = ex.conn ?? {}, sent = ex.sent ?? {}
  const nPosts = b.posts.length
  const xlsx = async () => {
    await runExport('xlsx-calc', b, calc, st)
    patch(id, (s) => { s.ex = { ...s.ex, xl: true } })
  }
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 90, display: 'flex', justifyContent: 'center', alignItems: 'flex-start', padding: '9vh 16px 16px' }}>
      <button className="b" onClick={onClose} aria-label="Stäng export" tabIndex={-1} style={{ position: 'fixed', inset: 0, background: 'rgba(24,24,27,.34)', cursor: 'default', animation: 'fadeIn .14s ease both' }} />
      <div role="dialog" aria-modal="true" aria-labelledby="ex-h" className="card" data-testid="export-dialog" style={{ position: 'relative', width: 'min(560px,100%)', maxHeight: '82vh', display: 'flex', flexDirection: 'column', overflow: 'hidden', boxShadow: '0 24px 64px rgba(16,24,40,.28)', animation: 'fadeIn .14s ease both' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, padding: '20px 22px 14px' }}>
          <div style={{ minWidth: 0 }}>
            <h2 id="ex-h" style={{ margin: 0, fontSize: 17, fontWeight: 500, color: 'var(--ink)', letterSpacing: '-0.01em' }}>Exportera projektet</h2>
            <div className="ell num" style={{ fontSize: 13, color: 'var(--ink-2)', marginTop: 4 }}>{b.meta.name} · {nPosts} poster</div>
          </div>
          <button className="ib" onClick={onClose} aria-label="Stäng" style={{ width: 32, height: 32, flex: 'none', background: 'transparent' }}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </div>
        <div style={{ overflowY: 'auto', padding: '0 22px 20px' }}>
          <div className="lbl" style={{ margin: '2px 0 8px' }}>Ladda ner</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, padding: 14, border: '1px solid #EBEAE6', borderRadius: 14 }}>
            <span style={{ width: 40, height: 40, display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}><img src="/brand/export/excel.webp" alt="" style={{ display: 'block', width: 34, height: 'auto' }} /></span>
            <span style={{ flex: 1, minWidth: 0 }}><span style={{ display: 'block', fontSize: 14, fontWeight: 500, color: 'var(--ink)' }}>Excel <span style={{ fontWeight: 400, color: 'var(--ink-2)' }}>.xlsx</span></span></span>
            <button className="btnp" data-testid="export-xlsx" onClick={xlsx} style={{ height: 36, padding: '0 14px', fontSize: 13, flex: 'none' }}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19h14" /></svg>{ex.xl ? 'Nedladdad' : 'Ladda ner'}
            </button>
          </div>
          <div className="lbl" style={{ margin: '20px 0 8px' }}>Välj</div>
          <div style={{ border: '1px solid #EBEAE6', borderRadius: 14, overflow: 'hidden' }}>
            {APPS.map((a, i) => {
              const c = !!conn[a.k], sd = !!sent[a.k]
              const go = () => {
                if (!c) { patch(id, (s) => { s.ex = { ...s.ex, conn: { ...s.ex?.conn, [a.k]: true } } }); toast(`${a.name} är anslutet.`) }
                else { patch(id, (s) => { s.ex = { ...s.ex, sent: { ...s.ex?.sent, [a.k]: true } } }); toast(`Kalkylen är skickad till ${a.name}.`) }
              }
              return (
                <div key={a.k} data-testid={`export-app-${a.k}`} style={{ display: 'flex', alignItems: 'center', gap: 14, padding: '12px 14px', borderTop: i ? '1px solid #EBEAE6' : undefined }}>
                  <span style={{ width: 96, height: 40, display: 'flex', alignItems: 'center', justifyContent: 'flex-start', flex: 'none' }}><img src={a.logo} alt={a.name} style={{ display: 'block', ...a.ls }} /></span>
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
        </div>
      </div>
    </div>
  )
}
