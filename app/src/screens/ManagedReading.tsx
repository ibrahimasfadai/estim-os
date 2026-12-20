import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { CheckCircle2, CirclePause, WifiOff } from 'lucide-react'
import { checkedPreview, type Preview } from '../app/preview'
import { UNREAD } from '../app/reading'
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
  invalid_input: 'Det gick inte att verifiera underlaget. Kontakta Estim. Skicka inte in igen.',
  revoked: 'Behörigheten att läsa underlaget har ändrats. Kontakta projektägaren.',
  attempts_exhausted: 'Lästjänsten avbröts flera gånger. Kontakta Estim för hjälp med den här läsningen.',
  reconciliation: 'Kostnaden för ett svar är oklar. Estim måste kontrollera debiteringen innan läsningen kan fortsätta.',
  provider_refused: 'Lästjänsten nekade begäran. Kontakta Estim.',
  provider_blocked: 'Lästjänsten blockerade en del av underlaget. Kontakta Estim.',
  invalid_provider_answer: 'Lästjänstens svar gick inte att kontrollera. Kontakta Estim.',
}

// A managed reading needs the whole submission, including the contents of archives.
const unread = {
  ...UNREAD,
  type: 'Filtypen stöds inte. Be beställaren om en PDF med samma innehåll.',
  'zip-large': 'Zip-filen blir för stor när den packas upp. Be om ett mindre, komplett underlag.',
}

export function fileStop(s: Pick<Progress, 'state' | 'reason' | 'failure' | 'files' | 'own' | 'steps' | 'preview'>) {
  if (s.state !== 'stopped' || !s.failure || (s.reason !== 'reader_failed' && s.reason !== 'invalid_input')) return
  const { reason, step, file } = s.failure
  if (reason === 'input-unavailable') {
    const text = 'Den sparade versionen gick inte att hämta eller stämde inte med originalet.'
    return {
      heading: 'Läsningen stannade vid filhämtningen', issues: file ? [{ name: file, text }] : [], upload: false,
      note: 'Kontakta Estim för hjälp med lagringen. Skicka inte in igen.',
    }
  }
  if (s.reason !== 'reader_failed' || step !== 'intake') return
  const files = s.files ?? []
  const issues: { name: string; text: string }[] = []
  if (reason === 'unsupported') {
    for (const f of files) {
      if (f.kind === 'unread') issues.push({
        name: f.name,
        text: f.reason && Object.hasOwn(unread, f.reason) ? unread[f.reason] : 'Filen kunde inte läsas.',
      })
    }
  } else if (reason === 'too-large' && file && files.some(f => f.name === file)) {
    issues.push({ name: file, text: 'PDF-sidan är för stor. Be beställaren om en mindre PDF med samma innehåll.' })
  } else return
  if (!issues.length) return { issues, upload: false, note: 'Filkontrollen kunde inte slutföras. Kontakta Estim.' }
  const heading = `${plural(issues.length, 'fil', 'filer')} stoppade läsningen`
  if (s.steps !== 0 || s.preview) return { heading, issues, upload: false, note: 'Kontakta Estim innan du går vidare. Skicka inte in igen.' }
  return {
    heading, issues, upload: s.own,
    note: s.own
      ? 'Byt ut filerna i en kopia. Ladda upp hela det rättade underlaget som ett nytt projekt. Originalen ligger kvar här.'
      : 'Be projektägaren ladda upp hela det rättade underlaget som ett nytt projekt.',
  }
}

export function managedNote(s: Pick<Progress, 'state' | 'reason' | 'failure' | 'total' | 'steps'>) {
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
  if (s.failure?.reason === 'too-large') return s.steps === 0
    ? 'En del av underlaget är för stor för lästjänsten. Dela upp filerna i en kopia. Ta med alla delar i ett nytt projekt.'
    : 'En del av underlaget är för stor för lästjänsten. Kontakta Estim. Skicka inte in igen.'
  if (s.failure?.reason === 'record') return 'Det gick inte att verifiera läsningens resultat. Kontakta Estim.'
  if (s.failure?.reason === 'gateway') return 'Lästjänsten kunde inte ta emot fler frågor. Kontakta Estim.'
  if (s.failure?.section) return `Avsnittet ”${s.failure.section}” kunde inte färdigställas. Kontrollera underlaget för avsnittet.`
  const step = s.failure?.step?.split('-')[0]
  if (step === 'form') return 'Anbudsformuläret kunde inte läsas färdigt. Kontrollera svarsfälten i originalet.'
  if (step === 'frame') return 'Det gick inte att fördela kraven på kalkylens avsnitt. Granska kraven nedan.'
  if (step === 'review' || step === 'check') return 'Slutkontrollen misslyckades. Kalkylen behöver granskas av Estim.'
  if (!s.total) return 'Det gick inte att läsa sidorna. Kontakta Estim innan du skickar in igen.'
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
  const diagnosis = s && !note ? fileStop(s) : undefined
  const affected = new Set(diagnosis?.issues.map(i => i.name))
  const remaining = affected.size ? s?.files?.filter(f => !affected.has(f.name)) : s?.files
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
              {diagnosis?.heading ?? heading}
            </h2>
            {diagnosis && affected.size > 0 && (
              <section aria-label="Filer som stoppade läsningen" style={{ display: 'grid', gap: 12, margin: '14px 0', padding: 14, borderRadius: 12, background: 'var(--A-bg)', fontSize: 14, lineHeight: 1.5, maxHeight: 260, overflowY: 'auto' }}>
                {diagnosis.issues.map(({ name, text }, i) => <div key={i}>
                  <strong><bdi>{name}</bdi></strong>
                  <div>{text}</div>
                </div>)}
              </section>
            )}
            <p style={{ margin: '6px 0 16px', fontSize: 14, color: 'var(--ink-2)', lineHeight: 1.5 }}>
              {note ?? diagnosis?.note ?? managedNote(s)}
              {diagnosis && !!(s.requirements || s.tallies) && ' Du kan fortfarande granska de kontrollerade citaten nedan.'}
            </p>
            {diagnosis && <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, marginBottom: 18 }}>
              {diagnosis.upload && <Link className="btnp" to="/nytt">Ladda upp rättat underlag</Link>}
              <Link className="btn" to="/projekt">Till aktiva projekt</Link>
            </div>}
            <div className="num" style={{ display: 'grid', gap: 6, fontSize: 14, whiteSpace: 'normal' }}>
              {diagnosis && <span className="lbl">Vid uppladdningen</span>}
              <span>{fmtNum(s.verified_bytes)} av {fmtNum(s.total_bytes)} byte verifierade</span>
              <span>{fmtNum(s.verified_files)} av {plural(s.total_files, 'fil', 'filer')} {s.total_files === 1 ? 'kontrollerad' : 'kontrollerade'}</span>
              {diagnosis && s.total !== null && <span className="lbl" style={{ marginTop: 6 }}>Läsning</span>}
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
      {!!remaining?.length && <FileCheck files={remaining} title={affected.size ? 'Övriga filer' : undefined} />}
    </main>
  )
}
