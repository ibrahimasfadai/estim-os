// With the backend: whether the estimator's changes are stored.
import { StatusGlyph } from '../ui/StatusGlyph'
import { runOf } from '../projects'
import { discardReplaced, mine, useSync } from '../state/sync'
import { accountId, useMe } from './me'

const changes = (n: number) => `${n} ${n === 1 ? 'ändring' : 'ändringar'}`

export function SaveStatus() {
  const me = useMe((s) => accountId(s.me))
  const outbox = mine(useSync((s) => s.outbox), me)
  const failing = useSync((s) => s.failing)
  const saved = useSync((s) => s.saved)
  const replaced = outbox.filter((x) => x.replaced)
  const waiting = outbox.length - replaced.length
  const onOldRun = replaced.some((x) => x.change.run_id === runOf(x.slug))

  const line = { display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--ink-2)', whiteSpace: 'nowrap' } as const
  const link = { color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3, fontSize: 13 } as const
  return (
    <>
      <span role="status" data-testid="save-status" style={line}>
        {replaced.length > 0 ? (
          <>
            <StatusGlyph kind="x" />
            {onOldRun ? `Resultatet har ersatts av en ny körning. ${changes(replaced.length)} sparades inte.` : `${changes(replaced.length)} på ett tidigare resultat sparades inte.`}
            {onOldRun
              ? <button className="b" onClick={() => location.reload()} style={link}>Ladda om</button>
              : <button className="b" onClick={discardReplaced} style={link}>Släng</button>}
          </>
        ) : waiting === 0 ? (
          saved && <><StatusGlyph kind="check" />Sparat</>
        ) : failing ? (
          <><StatusGlyph kind="x" />Inte sparat, försöker igen ({waiting})</>
        ) : (
          <><StatusGlyph kind="ring" />Sparar …</>
        )}
      </span>
    </>
  )
}
