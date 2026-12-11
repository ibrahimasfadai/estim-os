/** Estim brand marks. Embedded as <img> so the SVGs' own CSS never leaks into the app.
 * Changing `play` (e.g. a counter) restarts the intro animation. */
export function EstimWordmark({ height = 26, play = 0 }: { height?: number; play?: number }) {
  return <img key={play} src={`/brand/estim-wordmark.svg?r=${play}`} alt="estim" style={{ height, width: 'auto', display: 'block' }} />
}
export function EstimIcon({ size = 40, play = 0 }: { size?: number; play?: number }) {
  return <img key={play} src={`/brand/estim-icon.svg?r=${play}`} alt="" style={{ width: size, height: size, display: 'block' }} />
}
