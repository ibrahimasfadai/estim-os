/** Estim brand marks. Embedded as <img> so the SVGs' own CSS never leaks into the app.
 * Changing `play` (e.g. a counter) restarts the intro animation; `still` shows the icon's last frame, with no animation. */
export function EstimWordmark({ height = 26, play = 0 }: { height?: number; play?: number }) {
  return <img key={play} src={`/brand/estim-wordmark.svg?r=${play}`} alt="Estim" style={{ height, width: 'auto', display: 'block' }} />
}
export function EstimIcon({ size = 40, play = 0, still = false }: { size?: number; play?: number; still?: boolean }) {
  return <img key={play} src={`/brand/estim-icon.svg?r=${play}${still ? '#still' : ''}`} alt="" style={{ width: size, height: size, display: 'block' }} />
}
