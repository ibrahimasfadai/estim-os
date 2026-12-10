// Owner: U1. Warm the cache for the first storyboard beats while Home sits idle.
import { API, asset, loadBundle, loadManifest } from '../projects'

let started = false
export function preloadKolven() {
  if (started || API) return
  started = true
  const run = () => {
    loadBundle('kolven').catch(() => {})
    loadManifest('kolven').catch(() => {})
    const img = new Image()
    img.decoding = 'async'
    img.src = asset.page('kolven', 'bsk', 12)
    fetch(asset.dzi('kolven', 'e-63f-01-1100')).then((r) => (r.ok ? r.text() : '')).catch(() => '')
  }
  const w = window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }
  if (w.requestIdleCallback) w.requestIdleCallback(run, { timeout: 4000 })
  else setTimeout(run, 1200)
}
