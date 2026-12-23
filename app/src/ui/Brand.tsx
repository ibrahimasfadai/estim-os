/** Estim brand marks. */
export function EstimWordmark({ height = 26 }: { height?: number }) {
  return <img src="/brand/estim-wordmark.svg" alt="Estim" style={{ height, width: 'auto', display: 'block' }} />
}
export function EstimIcon({ size = 40 }: { size?: number }) {
  return <img src="/brand/estim-icon.svg" alt="" style={{ width: size, height: size, display: 'block' }} />
}
