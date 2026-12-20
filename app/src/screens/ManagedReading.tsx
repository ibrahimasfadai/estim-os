import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { CheckCircle2, CirclePause, WifiOff } from 'lucide-react'
import { checkedPreview, type Preview } from '../app/preview'
import { refreshProjects } from '../app/readings'
import { fmtNum, plural } from '../lib/format'
import { jobStatus, runAction, type Unfinished } from '../projects'
import { JobTimeline, guidance } from './JobTimeline'
import { FileCheck } from './Reading'
import { ReadingPreview } from './ReadingPreview'

type Reply = Awaited<ReturnType<typeof jobStatus>>
type Progress = Omit<Reply, 'preview'> & { preview?: Preview }

const title = {
  pending_verification: 'Kontrollerar filerna',
  queued: 'Läsningen står i kö',
  reading: 'Läser underlaget',
  stopped: 'Läsningen har stannat',
  completed: 'Utkastet är klart för granskning',
}

const stops: Record<string, string> = {
  cancelled: 'Läsningen avbröts. Du kan fortfarande granska de källor som hann kontrolleras.',
  expired: 'Tiden för filkontrollen gick ut. Kontakta Estim innan du skickar in filerna igen.',
  recovery_hold: 'Läsningen är spärrad efter återställning. Kontakta Estim.',
  invalid_input: 'En fil gick inte att verifiera. Kontrollera filerna och ladda upp underlaget igen.',
  revoked: 'Behörigheten att läsa underlaget har ändrats. Kontakta projektägaren.',
  attempts_exhausted: 'Lästjänsten avbröts flera gånger. Kontakta Estim för hjälp med den här läsningen.',
  reconciliation: 'Kostnaden för ett svar är oklar. Estim måste kontrollera debiteringen innan läsningen kan fortsätta.',
  provider_refused: 'Lästjänsten nekade begäran. Kontakta Estim.',
  provider_blocked: 'Lästjänsten blockerade en del av underlaget. Kontakta Estim.',
  invalid_provider_answer: 'Lästjänstens svar gick inte att kontrollera. Kontakta Estim.',
}

export function managedNote(s: Pick<Progress, 'state' | 'reason' | 'failure' | 'total'>) {
  if (s.state === 'completed') return 'Öppna kalkylen för att se aktuella mängder, källor och godkännande.'
  if (s.state !== 'stopped') return 'Du kan stänga fliken och följa läsningen under Aktiva projekt.'
  // fail_job uses different generic reasons for verification and reading. A billing stop still wins.
  if (s.failure?.reason === 'worker-capacity' && (s.reason === 'invalid_input' || s.reason === 'reader_failed')) {
    return 'Lästjänstens tillfälliga lagringsutrymme tog slut. Kontakta Estim för hjälp med den här läsningen.'
  }
  if (s.reason && stops[s.reason]) {
    const section = s.failure?.section
    return section ? `Avsnittet ”${section}” kunde inte färdigställas. ${stops[s.reason]}` : stops[s.reason]
  }
  if (s.failure?.reason === 'too-large') return 'En del av underlaget är för stor för lästjänsten. Dela upp filerna och försök igen.'
  if (s.failure?.reason === 'record') return 'Det gick inte att verifiera läsningens resultat. Kontakta Estim.'
  if (s.failure?.reason === 'gateway') return 'Lästjänsten kunde inte ta emot fler frågor. Kontakta Estim.'
  if (s.failure?.section) return `Avsnittet ”${s.failure.section}” kunde inte färdigställas. Kontrollera underlaget för avsnittet.`
  const step = s.failure?.step?.split('-')[0]
  if (step === 'form') return 'Anbudsformuläret kunde inte läsas färdigt. Kontrollera svarsfälten i originalet.'
  if (step === 'frame') return 'Det gick inte att fördela kraven på kalkylens avsnitt. Granska kraven nedan.'
  if (step === 'review' || step === 'check') return 'Slutkontrollen misslyckades. Kalkylen behöver granskas av Estim.'
  if (!s.total) return 'Det gick inte att läsa sidorna. Kontrollera filformaten och prova med ett nytt underlag.'
  return 'Alla krav kunde inte kontrolleras. Granska filerna och kontakta Estim.'
}

const card = { width: '100%', maxWidth: 700, padding: '22px clamp(16px, 4vw, 28px)' }

export default function ManagedReading({ entry }: { entry: Unfinished }) {
  const { id, run_id: run, reading: { job } } = entry
  const [shown, show] = useState<Progress>()
  const [offline, setOffline] = useState(false)
  const [stopping, setStopping] = useState(false)
  const [inspect, setInspect] = useState(false)
  const [check, setCheck] = useState(0)

  const closeInspection = () => {
    setInspect(false)
    show(current => current && { ...current, operations: undefined })
  }

  useEffect(() => {
    let live = true
    let prior: Preview | undefined
    let timer: ReturnType<typeof setTimeout>
    let expiry: ReturnType<typeof setTimeout>
    const poll = async () => {
      const start = performance.now()
      let delay = 1000
      try {
        const s = await jobStatus(id, run, prior?.version, inspect)
        if (!live) return
        if (s.tender !== id || s.run_id !== run) throw new Error('wrong reading')
        const preview = checkedPreview(id, run, s, prior)
        if ((s.preview && !preview) || s.requirements !== (preview?.rows.length ?? 0) ||
            s.tallies !== (preview?.tallies?.length ?? 0) ||
            (preview && (preview.processed !== s.processed || preview.total !== s.total))) throw new Error('inconsistent progress')
        if (inspect) {
          const ttl = Date.parse(s.operations?.expires ?? '') - Date.parse(s.timeline.now) - (performance.now() - start)
          clearTimeout(expiry)
          if (ttl > 0) expiry = setTimeout(closeInspection, Math.min(ttl, 2_000_000_000))
          else {
            delete s.operations
            setInspect(false)
          }
        }
        prior = preview
        show({ ...s, preview })
        setOffline(false)
        if (s.state !== job) void refreshProjects().catch(() => {})
        if (s.state === 'completed' || s.state === 'stopped') delay = 10_000
      } catch {
        if (!live) return
        setInspect(false)
        prior = undefined
        show(undefined)
        setOffline(true)
      }
      timer = setTimeout(poll, delay)
    }
    void poll()
    return () => { live = false; clearTimeout(timer); clearTimeout(expiry) }
  }, [id, run, job, check, inspect])

  const stop = async () => {
    setStopping(true)
    await runAction(id, run, 'cancel', '')
    // A lost response is ambiguous. Read the job again before offering another action.
    show(undefined)
    setCheck(n => n + 1)
    setStopping(false)
  }

  const s = shown
  const note = s && guidance(s)
  const heading = s?.state === 'pending_verification' && s.timeline.queue_seconds !== null
    ? 'Filkontrollen står i kö' : s?.reason === 'cancelled' ? 'Läsningen är avbruten' : s && title[s.state]
  const done = s?.state === 'completed'
  const stopped = s?.state === 'stopped'
  return (
    <main data-testid="managed-reading" style={{ width: '100%', padding: '22px clamp(10px, 3vw, 28px) 64px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16, overflowWrap: 'anywhere' }}>
      <section className="card" style={card}>
        {!s ? <div role="status">{offline ? <><WifiOff size={16} /> Kontakten bröts. Vi försöker igen automatiskt.</> : 'Hämtar läsningen …'}</div> : <>
          <div aria-live="polite">
            <h2 style={{ margin: 0, display: 'flex', gap: 10, alignItems: 'center', fontWeight: 500, fontSize: 19 }}>
              {done && <CheckCircle2 size={20} color="var(--B-fg)" />}
              {stopped && <CirclePause size={20} color="var(--A-fg)" />}
              {heading}
            </h2>
            <p style={{ margin: '6px 0 16px', fontSize: 14, color: 'var(--ink-2)', lineHeight: 1.5 }}>{note ?? managedNote(s)}</p>
            <div className="num" style={{ display: 'grid', gap: 6, fontSize: 14, whiteSpace: 'normal' }}>
              <span>{fmtNum(s.verified_bytes)} av {fmtNum(s.total_bytes)} byte verifierade</span>
              <span>{fmtNum(s.verified_files)} av {plural(s.total_files, 'fil', 'filer')} {s.total_files === 1 ? 'kontrollerad' : 'kontrollerade'}</span>
              {s.total !== null && <span>{fmtNum(s.processed)} av {plural(s.total, 'sida', 'sidor')} {s.total === 1 ? 'läst' : 'lästa'}</span>}
              {s.preview && <span>{fmtNum(s.requirements)} krav med kontrollerade citat · {plural(s.tallies, 'preliminär mängd', 'preliminära mängder')}</span>}
            </div>
          </div>
          <JobTimeline job={s} inspect={inspect} onInspect={open => open ? setInspect(true) : closeInspection()} />
          {done && <Link className="btnp" style={{ marginTop: 16 }} to={`/p/${id}/moment`}>Granska kalkylen</Link>}
          {s.own && !done && !stopped && <>
            {check > 0 && !stopping && <p role="alert">Läsningen har inte avbrutits. Försök igen om du vill stoppa den.</p>}
            <button className="btn" disabled={stopping} onClick={() => void stop()} style={{ marginTop: 16 }}>
              {stopping ? 'Avbryter …' : check > 0 ? 'Försök avbryta igen' : 'Avbryt läsningen'}
            </button>
          </>}
        </>}
      </section>
      {done && s?.draft && <section className="card" style={card}>
        <h3 style={{ margin: '0 0 12px', fontSize: 16, fontWeight: 500 }}>Kalkylutkast · {plural(s.draft.length, 'post', 'poster')}</h3>
        <p className="lbl">Ursprungliga mängder före granskning</p>
        {s.draft.map(p => <div key={p.nr} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, padding: '10px 0', fontSize: 14, borderTop: '1px solid var(--row)' }}>
          <span>{p.nr} · {p.name}</span><span className="num">{p.q === null ? 'Okänt antal' : `${p.q.toLocaleString('sv-SE', { maximumSignificantDigits: 17 })} ${p.unit}`}</span>
        </div>)}
      </section>}
      {s?.preview && <ReadingPreview key={s.preview.attempt} preview={s.preview} />}
      {s?.files && <FileCheck files={s.files} />}
    </main>
  )
}
