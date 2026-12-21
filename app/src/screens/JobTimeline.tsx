import { Clock3, ShieldCheck } from 'lucide-react'
import { plural } from '../lib/format'
import type { jobStatus } from '../projects'

type Job = Awaited<ReturnType<typeof jobStatus>>
type Bills = NonNullable<Job['operations']>['job']
const refusals = {
  paused: 'Modelltjänsten är pausad.',
  day: 'Begäran ryms inte i dagens budget.',
  month: 'Begäran ryms inte i månadens budget.',
  experiment: 'Begäran ryms inte i den totala budgeten.',
  busy: 'Andra läsningar har reserverat det återstående utrymmet.',
}
const outcome = { sealed: 'Verifierat', expired: 'Tidsgräns passerad', stopped: 'Stoppat', completed: 'Klart' }
const time = (stamp: string) => new Date(stamp).toLocaleTimeString('sv-SE')
const elapsed = (now: string, since: string) => Math.max(0, Math.floor((Date.parse(now) - Date.parse(since)) / 1000))
function duration(seconds: number) {
  if (seconds < 1) return 'under 1 s'
  if (seconds < 60) return `${Math.floor(seconds)} s`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ${Math.floor(seconds % 60)} s`
  return `${Math.floor(seconds / 3600)} tim ${Math.floor(seconds / 60) % 60} min`
}

export function guidance({ state, reason, processed, timeline: t }: Pick<Job, 'state' | 'reason' | 'processed' | 'timeline'>) {
  if (state === 'completed') return null
  if (state === 'stopped') {
    if (reason === 'reconciliation') return 'Svar eller debitering saknas. Estim måste kontrollera båda innan läsningen kan fortsätta. Skicka inte in igen.'
    if (t.refusal && reason === 'reader_failed') return `${refusals[t.refusal]} Kontakta Estim. Skicka inte in igen.`
    return null
  }
  const longWait = t.queue_seconds !== null && t.queue_seconds >= 120
  if (t.expired) {
    const action = longWait ? 'Kontakta Estim för att kontrollera' : 'Estim kontrollerar'
    return `Arbetet har avbrutits. ${action} om det kan fortsätta säkert. Skicka inte in igen.`
  }
  if (t.queue_seconds !== null) return longWait
    ? 'Lång väntan i kön. Kontakta Estim för att kontrollera behörighet och kapacitet. Skicka inte in igen.'
    : 'Väntar på en ledig lästjänst. Du kan stänga fliken och följa arbetet under Aktiva projekt.'
  if (elapsed(t.now, t.progress ?? t.attempts.at(-1)?.started ?? t.submitted) >= 120)
    return 'Inga nya framsteg på två minuter. Kontakta Estim om arbetet står still. Skicka inte in igen.'
  if (t.first_source_ms === null && elapsed(t.now, t.submitted) >= 120)
    return processed ? 'Sidor har lästs men ingen källa har kunnat visas. Be Estim kontrollera underlaget innan du räknar vidare.'
      : 'Ingen källa har kunnat visas än. Kontakta Estim om det dröjer.'
  return null
}

// The gateway counts ten decimal places per dollar. Keep the receipt string untouched for inspection.
const dollars = new Intl.NumberFormat('sv-SE', { maximumFractionDigits: 10 })
export function usd(raw: string | null) {
  if (raw === null) return 'Okänt belopp'
  const value = Number(raw)
  if (value < 1e-10 && raw.replaceAll('0', '').replace('.', '')) return '< 0,0000000001 USD'
  return `${dollars.format(value)} USD`
}

function Costs({ label, bills: b }: { label: string; bills: Bills }) {
  return (
    <div className="mono" style={{ display: 'grid', alignContent: 'start', minWidth: 0, gap: 3, overflowWrap: 'anywhere' }}>
      <strong>{label}</strong>
      <span>{b.known ? `${usd(b.usd)} · ${plural(b.known, 'känt belopp', 'kända belopp')}` : 'Inga kända belopp'}</span>
      <span className="lbl">Varav {b.failed} misslyckade och {b.late} sena svar</span>
      <span>Reserverat vid utskick · {usd(b.reserved_usd)} ({b.held})</span>
      <span>Okänd kostnad · {b.unknown} &nbsp; Saknat svar · {b.missing}</span>
      {(b.known > 0 || (b.held > 0 && b.reserved_usd !== null)) && <details>
        <summary style={{ cursor: 'pointer', padding: '4px 0' }}>Exakta belopp</summary>
        {b.known > 0 && <div>Känd kostnad · {b.usd} USD</div>}
        {b.held > 0 && b.reserved_usd !== null && <div>Reserverat · {b.reserved_usd} USD</div>}
      </details>}
    </div>
  )
}

export function JobTimeline({ job, inspect, onInspect }: { job: Omit<Job, 'preview'>; inspect: boolean; onInspect: (open: boolean) => void }) {
  const { timeline: t, operations, operator } = job
  const last = t.attempts.at(-1)
  const open = inspect && operations
  return (
    <section aria-label="Läsningens tidslinje" style={{ marginTop: 16, paddingTop: 14, borderTop: '1px solid var(--line)', display: 'grid', gap: 6, fontSize: 14 }}>
      {t.queue_seconds !== null && <span>Kötid {t.expired ? 'sedan avbrottet' : t.sealed ? 'för läsning' : 'för filkontroll'} · {duration(t.queue_seconds)}</span>}
      <span>Senaste framsteg · {t.progress ? time(t.progress) : 'Inga ännu'}</span>
      {last && !last.ended && job.state !== 'stopped' && <span>Senaste livstecken · {last.heartbeat ? time(last.heartbeat) : 'Väntar'}{t.expired && ' · Tidsgränsen har passerat'}</span>}
      <span>Första kontrollerade källa · {t.first_source_ms !== null ? duration(t.first_source_ms / 1000) : 'Ingen visad'}</span>
      <details>
        <summary style={{ cursor: 'pointer', padding: '6px 0' }}>
          <Clock3 size={14} style={{ verticalAlign: -2 }} /> Tidslinje · {t.attempts.length} försök
        </summary>
        <div className="lbl" style={{ display: 'grid', gap: 8, paddingLeft: 16, borderLeft: '2px solid var(--line)' }}>
          <span>Inskickat · {new Date(t.submitted).toLocaleString('sv-SE')}</span>
          {t.attempts.map((a, i) => <div key={a.started}>
            <strong>{a.phase === 'reading' ? 'Läsning' : 'Filkontroll'} {t.attempts.slice(0, i + 1).filter(row => row.phase === a.phase).length}/3 · {time(a.started)}{a.ended && `–${time(a.ended)}`}</strong>
            <div>{a.outcome ? outcome[a.outcome] : job.state === 'stopped' ? 'Stoppat' : 'Pågår'} · Kötid {duration(a.wait_seconds)}</div>
            {a.heartbeat && <div>Livstecken · {time(a.heartbeat)}</div>}
            {a.outcome === 'sealed' && t.sealed && <div>Redo för läsning · {time(t.sealed)}</div>}
          </div>)}
          {t.finished && <span>Avslutat · {time(t.finished)}</span>}
        </div>
      </details>
      {(operator || operations) && <button className="btn" aria-expanded={inspect} onClick={() => onInspect(!inspect)} style={{ justifySelf: 'start' }}>
        <ShieldCheck size={16} /> {inspect ? 'Dölj driftvy' : 'Visa driftvy'}
      </button>}
      {open && <section aria-label="Driftvy" style={{ background: 'var(--B-bg)', padding: 14, borderRadius: 12, display: 'grid', gap: 12 }}>
        <span className="lbl">Åtkomst loggas · Gäller till {time(open.expires)}</span>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 240px), 1fr))', gap: 14 }}>
          <Costs label="Den här läsningen" bills={open.job} />
          <Costs label={`Företaget · ${plural(open.firm.jobs, 'läsning', 'läsningar')} med åtkomst`} bills={open.firm} />
        </div>
        {(open.job.missing > 0 || open.job.unknown > 0) && <strong>Kör inte om läsningen. Stäm av fakturan och återställ rätt svar.</strong>}
        {open.job.denied > 0 && <strong>Kontrollera lästjänstens behörighet hos leverantören.</strong>}
        {t.expired && <span>Kontrollera om lästjänsten har stannat och om databasen går att nå.</span>}
      </section>}
    </section>
  )
}
