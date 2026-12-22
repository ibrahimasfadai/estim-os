// Owner: U1. Integration: the calculation in Excel, the purchase list for Symbrio, and the systems the customer prices
// and buys in (reference design Main.dc.html 1307–1336). No system connects yet, and its row says so.
import { useEffect, useState, type ReactNode } from 'react'
import { doneRun, useCanEdit, useReadings } from '../app/readings'
import { useStore } from '../state/store'
import { runExport } from '../export'
import { download, toast } from '../export/download'
import { fileSafe } from '../export/model'
import { purchaseCsv } from '../export/purchases'
import { hasCalc, partialText } from '../lib/truth'
import { api, runPath } from '../projects'
import { useProject } from './context'
import { useGoTab } from './tabs/parts/ov-shared'

/** Wordmarks drawn as text, no image files for these two. */
const PpMark = () => (
  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11, color: '#17162B', letterSpacing: '-0.01em' }}>
    <svg width="12" height="14" viewBox="0 0 12 14" aria-hidden="true"><path d="M2 13V1h4.5a3.5 3.5 0 0 1 0 7H2" fill="none" stroke="#17162B" strokeWidth="2.2" /></svg>Projektportalen
  </span>
)
const SymMark = () => <span style={{ fontSize: 21, fontWeight: 500, color: '#4FB26B', letterSpacing: '-0.02em', lineHeight: 1 }}>symbrio</span>
/** Each system by its logo, in a 96 × 40 slot (reference design §21). */
const APPS: { name: string; logo: ReactNode }[] = [
  { name: 'Wikells Byggberäkningar', logo: <img src="/brand/export/wik.png" alt="Wikells Byggberäkningar" style={{ display: 'block', height: 38, width: 38, objectFit: 'contain' }} /> },
  { name: 'Hantverksdata', logo: <img src="/brand/export/hvd.png" alt="Hantverksdata" style={{ display: 'block', height: 'auto', width: 92, objectFit: 'contain' }} /> },
  { name: 'Projektportalen', logo: <PpMark /> },
  { name: 'Symbrio', logo: <SymMark /> },
]
const CSV_TOLD = 'Mängdlistan är nedladdad. Läs in den i Symbrio för att be grossisterna om pris.'

/** What the server builds for a private reading: the Excel file, whose owner's download approves the version on
 * screen, or the purchase list, which approves nothing. */
const FILE = {
  export: { testid: 'export-xlsx', primary: true, ext: 'xlsx', told: undefined },
  purchases: { testid: 'export-csv', primary: false, ext: 'csv', told: CSV_TOLD },
} as const
type Action = keyof typeof FILE

const square = { width: 40, height: 40, display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none', borderRadius: 10, background: '#F3F2EF', color: 'var(--ink)' } as const

function DownloadButton({ action, label, onClick, busy = false }: { action: Action; label: string; onClick: () => void; busy?: boolean }) {
  return (
    <button className={FILE[action].primary ? 'btnp' : 'btn'} data-testid={FILE[action].testid} onClick={onClick} disabled={busy} style={{ height: 36, padding: '0 14px', fontSize: 13, flex: 'none' }}>
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19h14" /></svg>{label}
    </button>
  )
}

function FileRow({ icon, title, ext, sub, children }: { icon: ReactNode; title: string; ext: string; sub: string; children: ReactNode }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 14, padding: 14, border: '1px solid #EBEAE6', borderRadius: 14, marginTop: 8 }}>
      {icon}
      <span style={{ flex: 1, minWidth: 0 }}>
        <span style={{ display: 'block', fontSize: 14, fontWeight: 500, color: 'var(--ink)' }}>{title} <span style={{ fontWeight: 400, color: 'var(--ink-2)' }}>.{ext}</span></span>
        <span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{sub}</span>
      </span>
      {children}
    </div>
  )
}

/** A private reading's files come from the server. Anyone but the owner downloads only a version the owner approved
 * that nobody changed since. While a post lacks its quantity, the Excel row leads to Komplettera instead and the
 * purchase list waits. */
function ReviewDownload({ action, onClose }: { action: Action; onClose: () => void }) {
  const { id, review, reload, saved } = useProject()
  const run = useReadings((s) => doneRun(s, id))
  const goTab = useGoTab()
  const [busy, setBusy] = useState(false)
  const [got, setGot] = useState<string>()
  if (!review || !run) return null
  const left = review.blocked.length
  if (left) return action === 'export' ? (
    <button className="b num" data-testid="export-open" onClick={() => { onClose(); goTab('komplettera') }} style={{ flex: 'none', fontSize: 13, color: 'var(--ink-2)', padding: '0 4px' }}>{left} att åtgärda →</button>
  ) : null
  if (review.role !== 'owner' && !review.approved) return null
  const file = `${review.name}.${FILE[action].ext}`
  const take = async () => {
    setBusy(true)
    try {
      // A quantity being saved makes a new version: the download approves the one that save answered.
      const { revision } = (await saved()) ?? review
      const r = await api(runPath(id, run) + '/review/' + action, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ revision }),
        signal: AbortSignal.timeout(30000),
      })
      if (r.status === 409) {
        await reload()
        toast('Kalkylen har ändrats.')
        return
      }
      if (!r.ok) throw new Error(`${action} ${r.status}`)
      download(await r.blob(), file, FILE[action].told)
      setGot(revision)
      void reload()
    } catch {
      toast(`${file} är inte nedladdad.`)
      await reload()
    } finally {
      setBusy(false)
    }
  }
  const done = got === review.revision || (action === 'export' && review.role === 'owner' && review.approved)
  return <DownloadButton action={action} label={done ? 'Nedladdad' : 'Ladda ner'} busy={busy} onClick={() => void take()} />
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
  const xlsx = async () => {
    await runExport('xlsx-calc', b, calc, st)
    patch(id, (s) => { s.ex = { ...s.ex, xl: true } })
  }
  const csv = () => {
    download(purchaseCsv(b.products), `${fileSafe(b.meta.name)}.csv`, CSV_TOLD)
    patch(id, (s) => { s.ex = { ...s.ex, csv: true } })
  }
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 90, display: 'flex', justifyContent: 'center', alignItems: 'flex-start', padding: '9vh 16px 16px' }}>
      <button className="b" onClick={onClose} aria-label="Stäng export" tabIndex={-1} style={{ position: 'fixed', inset: 0, background: 'rgba(24,24,27,.34)', cursor: 'default', animation: 'fadeIn .14s ease both' }} />
      <div role="dialog" aria-modal="true" aria-label="Integration" className="card" data-testid="export-dialog" style={{ position: 'relative', width: 'min(560px,100%)', maxHeight: '82vh', display: 'flex', flexDirection: 'column', overflow: 'hidden', boxShadow: '0 24px 64px rgba(16,24,40,.28)', animation: 'fadeIn .14s ease both' }}>
        <div style={{ display: 'flex', justifyContent: 'flex-end', padding: '12px 12px 0' }}>
          <button className="ib" onClick={onClose} aria-label="Stäng" style={{ width: 32, height: 32, flex: 'none', background: 'transparent' }}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </div>
        <div style={{ overflowY: 'auto', padding: '0 22px 20px' }}>
          {hasCalc(b) && <>
            <div className="lbl" style={{ margin: '2px 0 0' }}>Ladda ner</div>
            {partialText(b) && <p data-testid="export-outside" className="num" style={{ margin: '8px 0 0', fontSize: 13, color: 'var(--danger)' }}>{partialText(b)}</p>}
            <FileRow icon={<span style={{ ...square, background: 'none' }}><img src="/brand/export/excel.webp" alt="" style={{ display: 'block', width: 34, height: 'auto' }} /></span>}
              title="Kalkyl i Excel" ext="xlsx" sub="Moment, timmar och priser. Går att läsa in i Wikells.">
              {review ? <ReviewDownload action="export" onClose={onClose} /> : <DownloadButton action="export" label={ex.xl ? 'Nedladdad' : 'Ladda ner'} onClick={() => void xlsx()} />}
            </FileRow>
            <FileRow icon={<span style={square}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 4h14v16H5zM5 9h14M5 14h14M10 4v16" /></svg></span>}
              title="Mängdlista för inköp" ext="csv" sub={`${b.products.length} artiklar med E-nummer och mängd. Läses in i Symbrio som inköpsförfrågan.`}>
              {review ? <ReviewDownload action="purchases" onClose={onClose} /> : <DownloadButton action="purchases" label={ex.csv ? 'Nedladdad' : 'Ladda ner'} onClick={csv} />}
            </FileRow>
          </>}
          <div className="lbl" style={{ margin: '20px 0 8px' }}>Integrationer</div>
          <div style={{ border: '1px solid #EBEAE6', borderRadius: 14, overflow: 'hidden' }}>
            {APPS.map(({ name, logo }, i) => (
              <div key={name} data-testid="export-app" style={{ display: 'flex', alignItems: 'center', gap: 14, padding: '12px 14px', borderTop: i ? '1px solid #EBEAE6' : undefined }}>
                <span style={{ width: 96, height: 40, display: 'flex', alignItems: 'center', justifyContent: 'flex-start', flex: 'none' }}>{logo}</span>
                <span style={{ flex: 1, minWidth: 0 }}>
                  <span style={{ display: 'block', fontSize: 14, fontWeight: 500, color: 'var(--ink)' }}>{name}</span>
                  <span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2, lineHeight: 1.45 }}>Inte ansluten</span>
                </span>
                <button className="btn" onClick={() => toast(`${name} går inte att ansluta än.`)} style={{ height: 34, padding: '0 14px', fontSize: 13, flex: 'none' }}>Anslut</button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
