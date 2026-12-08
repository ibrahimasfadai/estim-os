/** Save a Blob as a file and confirm with a toast "<filnamn> är nedladdad." */
export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.rel = 'noopener'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 4000)
  toast(`${name} är nedladdad.`)
}

let host: HTMLDivElement | null = null
let timer: number | undefined

/** reference design toast: fixed bottom centre, dark, 13.5px, close ×. Replaces any toast already shown. */
export function toast(msg: string) {
  if (!host) {
    host = document.createElement('div')
    host.setAttribute('role', 'status')
    host.setAttribute('aria-live', 'polite')
    host.dataset.testid = 'toast'
    Object.assign(host.style, {
      position: 'fixed', left: '50%', bottom: '24px', transform: 'translateX(-50%)', zIndex: '60',
      width: 'max-content', maxWidth: 'min(560px, calc(100% - 32px))',
      display: 'flex', alignItems: 'center', gap: '14px',
      background: '#17162B', color: '#fff', borderRadius: '14px', padding: '12px 14px 12px 18px',
      fontFamily: 'var(--font)', fontSize: '14px', lineHeight: '1.5', boxShadow: 'var(--sh-toast)',
      animation: 'fadeIn .18s ease both',
    } satisfies Partial<CSSStyleDeclaration>)
  }
  const h = host
  // above the "Ändra kalkylen" bar when a project shows it
  h.style.bottom = document.querySelector('[data-askbar]') ? '88px' : '24px'
  h.replaceChildren()
  const t = document.createElement('span')
  t.textContent = msg
  const x = document.createElement('button')
  x.type = 'button'
  x.setAttribute('aria-label', 'Stäng')
  x.textContent = '×'
  Object.assign(x.style, { border: '0', background: 'none', color: '#D4D4D8', fontSize: '18px', lineHeight: '1', cursor: 'pointer', padding: '0 2px' })
  x.onclick = () => h.remove()
  h.append(t, x)
  document.body.appendChild(h)
  window.clearTimeout(timer)
  timer = window.setTimeout(() => h.remove(), 5200)
}
