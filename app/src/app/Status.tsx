// A private project's bid status in its header (map §7.1-7.3): the pill with its dot, which opens the status menu for an
// editor or owner, the dialog of a status that asks first, and the line after the pill. A viewer sees the pill alone.
import { useState, type CSSProperties } from 'react'
import { createPortal } from 'react-dom'
import { Check, ChevronDown } from 'lucide-react'
import { DIALOG, REASONS, STATUS, STATUSES, asked, bidMeta, kronor, markedAs, setBid, bidStatus, type Asked, type Bid, type BidStatus } from './bid'
import { useReadings } from './readings'
import { toast } from '../export/download'
import { fmtDate, fmtNum, parseDate } from '../lib/format'

/** A status's 7 px dot; Ny's is a ring. */
export function Dot({ color, ring }: { color: string; ring?: boolean }) {
  return <span aria-hidden style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', ...(ring ? { boxShadow: `inset 0 0 0 1.5px ${color}` } : { background: color }) }} />
}
export const StatusDot = ({ s }: { s: BidStatus }) => <Dot color={STATUS[s].color} ring={STATUS[s].ring} />

const PILL: CSSProperties = { display: 'inline-flex', alignItems: 'center', gap: 7, height: 28, padding: '0 10px 0 12px', borderRadius: 999, background: 'var(--chip)', fontSize: 12.5, color: 'var(--ink)', whiteSpace: 'nowrap' }
const NONE: Bid = { status: 'new', amount: null, day: null, reason: null, note: null }

/** `result`: the tender's reading has given a result, so with no status set it is Räknas. */
export function StatusPill({ id, name, result }: { id: string; name: string; result: boolean }) {
  const bid = useReadings((s) => s.bids[id])
  const can = useReadings((s) => !!s.setsBid[id])
  const [open, setOpen] = useState(false)
  const [ask, setAsk] = useState<Asked | null>(null)
  const status = bidStatus(bid, result)
  const meta = bidMeta(bid)

  // The status stands once the API stored it; when it did not, the pill keeps the one before.
  const save = async (next: Bid, said: string) => {
    const stored = await setBid(id, next)
    if (stored) {
      useReadings.setState((s) => ({ bids: { ...s.bids, [id]: stored } }))
      toast(said)
    }
    return !!stored
  }
  const pick = (s: BidStatus) => {
    setOpen(false)
    if (asked(s)) setAsk(s)
    else void save({ ...NONE, status: s }, markedAs(name, s))
  }

  return (
    <span style={{ position: 'relative', display: 'inline-flex', alignItems: 'center', gap: 10 }}>
      {can ? (
        <button className="b" data-testid="status-pill" aria-haspopup="menu" aria-expanded={open} aria-label="Ändra status" onClick={() => setOpen(!open)} style={PILL}>
          <StatusDot s={status} />{STATUS[status].word}<ChevronDown size={11} strokeWidth={2.4} />
        </button>
      ) : <span data-testid="status-pill" style={PILL}><StatusDot s={status} />{STATUS[status].word}</span>}
      {meta && <span data-testid="status-meta" style={{ fontSize: 12.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>{meta}</span>}
      {open && (
        <>
          <button className="b" aria-label="Stäng statusmenyn" onClick={() => setOpen(false)} style={{ position: 'fixed', inset: 0, zIndex: 39, cursor: 'default', background: 'transparent' }} />
          <div role="menu" aria-label="Status" data-testid="status-menu" className="card" style={{ position: 'absolute', top: 34, left: 0, zIndex: 40, width: 268, padding: 6, boxShadow: '0 16px 40px rgba(16,24,40,.16)' }}>
            {STATUSES.map((s) => (
              <button key={s} className="b hov" role="menuitem" data-testid={`status-${s}`} onClick={() => pick(s)}
                style={{ display: 'flex', alignItems: 'center', gap: 10, width: '100%', padding: '8px 10px', borderRadius: 10, textAlign: 'left', background: s === status ? '#F7F6F3' : undefined }}>
                <StatusDot s={s} />
                <span style={{ flex: 1, minWidth: 0 }}>
                  <span style={{ display: 'block', fontSize: 13.5, color: 'var(--ink)' }}>{STATUS[s].word}</span>
                  <span style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)', marginTop: 1 }}>{STATUS[s].sub}</span>
                </span>
                {s === status && <Check size={14} strokeWidth={2.2} color="var(--ink)" />}
              </button>
            ))}
          </div>
        </>
      )}
      {ask && <Dialog s={ask} name={name} bid={bid ?? null} onCancel={() => setAsk(null)}
        onSave={async (b) => { if (await save(b, DIALOG[ask].saved(name))) setAsk(null) }} />}
    </span>
  )
}

/** Today in the estimator's own time zone, as an ISO day. */
const today = (t = new Date()) => new Date(t.getTime() - t.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)

/** The status dialog (map §7.3), filled with what the standing bid holds, else today. */
function Dialog({ s, name, bid, onCancel, onSave }: { s: Asked; name: string; bid: Bid | null; onCancel: () => void; onSave: (b: Bid) => Promise<void> }) {
  const d = DIALOG[s]
  const reasons = d.why ? REASONS[s as 'lost' | 'declined'] : {}
  const [sum, setSum] = useState(bid?.amount == null ? '' : fmtNum(bid.amount))
  const [day, setDay] = useState(fmtDate(bid?.day ?? today()))
  const [reason, setReason] = useState(bid?.reason && bid.reason in reasons ? bid.reason : null)
  const [note, setNote] = useState(bid?.note ?? '')
  const [busy, setBusy] = useState(false)
  const iso = d.sum ? parseDate(day) : null
  const amount = d.sum ? kronor(sum) : null
  const save = async () => {
    if (busy || iso === undefined || amount === undefined) return
    setBusy(true)
    await onSave({ status: s, amount, day: iso, reason: d.why ? reason : null, note: note.trim() || null })
    setBusy(false)
  }
  const field = { display: 'flex', flexDirection: 'column', gap: 6 } as const
  return createPortal(
    <div style={{ position: 'fixed', inset: 0, zIndex: 60, display: 'flex', justifyContent: 'center', alignItems: 'flex-start', padding: '10vh 16px 16px' }}>
      <button className="b" aria-label="Avbryt" onClick={onCancel} style={{ position: 'fixed', inset: 0, background: 'rgba(24,24,27,.34)', cursor: 'default' }} />
      <form role="dialog" aria-modal="true" aria-labelledby="status-title" data-testid="status-dialog" className="card" onSubmit={(e) => { e.preventDefault(); void save() }}
        onKeyDown={(e) => { if (e.key === 'Escape') onCancel() }}
        style={{ position: 'relative', width: 'min(500px, 100%)', display: 'flex', flexDirection: 'column', overflow: 'hidden', boxShadow: '0 24px 64px rgba(16,24,40,.28)' }}>
        <div style={{ padding: '22px 24px 6px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5, color: 'var(--ink-2)' }}><StatusDot s={s} />{name}</div>
          <h2 id="status-title" style={{ margin: '8px 0 0', fontSize: 21, fontWeight: 400, letterSpacing: '-0.01em', color: 'var(--ink)' }}>{d.title}</h2>
          {d.sub && <div style={{ fontSize: 13, color: 'var(--ink-2)', marginTop: 4, lineHeight: 1.5 }}>{d.sub}</div>}
        </div>
        <div style={{ padding: '14px 24px 6px', display: 'flex', flexDirection: 'column', gap: 14 }}>
          {d.sum && (
            <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 1fr', gap: 12 }}>
              <label style={field}><span className="lbl">{d.sum}</span>
                <span style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                  <input className="in num" data-testid="status-sum" inputMode="numeric" value={sum} onChange={(e) => setSum(e.target.value)} aria-invalid={amount === undefined} style={{ width: '100%', paddingRight: 36 }} />
                  <span style={{ position: 'absolute', right: 12, fontSize: 13, color: 'var(--ink-2)' }}>kr</span>
                </span>
              </label>
              <label style={field}><span className="lbl">Datum</span>
                <input className="in" data-testid="status-day" value={day} onChange={(e) => setDay(e.target.value)} aria-invalid={iso === undefined} style={{ width: '100%' }} />
              </label>
            </div>
          )}
          {d.why && (
            <div style={{ ...field, gap: 8 }}><span className="lbl">{d.why}</span>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {Object.entries(reasons).map(([key, label]) => (
                  <button key={key} type="button" className="b" aria-pressed={reason === key} onClick={() => setReason(reason === key ? null : key)}
                    style={{ height: 32, padding: '0 12px', borderRadius: 999, fontSize: 13, whiteSpace: 'nowrap', ...(reason === key ? { background: 'var(--primary)', color: '#fff' } : { color: 'var(--ink-2)', boxShadow: 'inset 0 0 0 1px var(--border)' }) }}>{label}</button>
                ))}
              </div>
            </div>
          )}
          <label style={field}><span className="lbl">Anteckning <span style={{ color: '#9A99A3' }}>(valfritt)</span></span>
            <textarea className="in" data-testid="status-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder={d.note} rows={3} maxLength={2000}
              style={{ width: '100%', height: 'auto', padding: '10px 12px', resize: 'vertical', lineHeight: 1.5 }} />
          </label>
        </div>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, padding: '16px 24px 22px' }}>
          <button type="button" className="btn" onClick={onCancel}>Avbryt</button>
          <button type="submit" className="btnp" data-testid="status-save" disabled={busy || iso === undefined || amount === undefined}>{d.save}</button>
        </div>
      </form>
    </div>,
    document.body,
  )
}
