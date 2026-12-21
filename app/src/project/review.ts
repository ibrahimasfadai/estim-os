// A private reading's figures and decisions (api/review.py). Only an answer of the server changes them: they load with
// the project, again on focus and when the browser is back online, and after each quantity saved (D53, D54, D55).
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, runPath } from '../projects'
import type { ProjectId } from '../types/bundle'
import { toast } from '../export/download'
import type { Review, ReviewPost } from '../types/review'

/** An assumed quantity nobody has changed, which the person may take as theirs as it stands (reference design §19,
 * Bekräfta; api/review.py, confirms). */
const confirms = (post: ReviewPost) => post.lvl === 'A' && !post.corrected && post.q != null

/** Whether the server takes this quantity for the post (api/review.py, takes): above zero, whole on a whole unit, and
 * another figure than it has unless it confirms an assumed one. */
export const takes = (post: ReviewPost, quantity: number | null | undefined): quantity is number =>
  quantity != null && quantity > 0 && (quantity !== post.q || confirms(post)) && !(post.whole && quantity % 1)

export interface Reviewed {
  /** The figures, null until they load and on a run this browser keeps. */
  review: Review | null
  /** Nothing could be loaded at all. A failed reload keeps the figures shown. */
  failed: boolean
  reload: () => Promise<void>
  /** Saves a post's quantity. Zero, a decimal on a whole unit or the same figure changes nothing. */
  correct: (nr: string, quantity: number | null) => void
  /** Settles once no quantity is being saved, with the figures the server answered last. */
  saved: () => Promise<Review | null>
}

export function useReview(id: ProjectId, run: string | undefined): Reviewed {
  const url = run ? runPath(id, run) + '/review' : null
  // What the server answered for one run; another run shows nothing until its own answer.
  const [answer, setAnswer] = useState<{ url: string | null; review: Review | null; failed: boolean }>({ url, review: null, failed: false })
  const review = answer.url === url ? answer.review : null
  const failed = answer.url === url && answer.failed
  const latest = useRef<{ url: string | null; review: Review | null }>({ url, review: null })
  // Loads and saves run one after another, so a late answer never replaces a newer one.
  const queue = useRef<Promise<void>>(Promise.resolve())
  const waiting = useRef(false)

  const show = useCallback((from: string, r: Review) => {
    if (latest.current.url !== from) return
    latest.current.review = r
    setAnswer({ url: from, review: r, failed: false })
  }, [])
  const enqueue = useCallback((task: () => Promise<void>) => (queue.current = queue.current.then(task).catch(() => {})), [])

  const load = useCallback(async (from: string) => {
    try {
      const r = await api(from, { signal: AbortSignal.timeout(15_000) })
      if (!r.ok) throw new Error(`${r.status}`)
      show(from, await r.json())
    } catch {
      if (latest.current.url === from && !latest.current.review) setAnswer({ url: from, review: null, failed: true })
    }
  }, [show])

  const reload = useCallback(() => {
    if (!url || waiting.current) return queue.current
    // A focus or a return online while the figures load needs no second load.
    waiting.current = true
    return enqueue(() => load(url).finally(() => { waiting.current = false }))
  }, [url, enqueue, load])

  const correct = useCallback((nr: string, quantity: number | null) => {
    const post = latest.current.review?.posts.find((p) => p.nr === nr)
    if (!url || !post || !takes(post, quantity)) return
    // a confirmation keeps the figure, so only the post's being corrected shows that it stood
    const confirming = quantity === post.q
    void enqueue(async () => {
      const shown = latest.current.review
      if (latest.current.url !== url || !shown) return
      try {
        const r = await api(url + '/correct', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ revision: shown.revision, nr, quantity }), signal: AbortSignal.timeout(30_000),
        })
        if (r.ok) return show(url, await r.json())
      } catch { /* a lost answer: what the server keeps decides */ }
      await load(url)
      const kept = latest.current.review?.posts.find((p) => p.nr === nr)
      if (latest.current.url === url && (kept?.q !== quantity || (confirming && !kept.corrected))) toast(`Post ${nr} är inte sparad.`)
    })
  }, [url, enqueue, load, show])

  useEffect(() => {
    latest.current = { url, review: null }
    waiting.current = false
    if (!url) return
    void reload()
    const again = () => void reload()
    window.addEventListener('focus', again)
    window.addEventListener('online', again)
    return () => {
      window.removeEventListener('focus', again)
      window.removeEventListener('online', again)
    }
  }, [url, reload])

  const saved = useCallback(() => queue.current.then(() => latest.current.review), [])
  return { review, failed, reload, correct, saved }
}
