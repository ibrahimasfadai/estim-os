/** Save a Blob as a file and confirm with a toast, "<filnamn> är nedladdad." unless it says more. */
export function download(blob: Blob, name: string, told = `${name} är nedladdad.`) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.rel = 'noopener'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 4000)
  toast(told)
}

let host: HTMLDivElement | null = null
/** Takes the toast away, as when the person is logged out. */
export const closeToast = () => host?.remove()

/** reference design toast: fixed bottom centre, dark, 13.5px, close ×, above any dialog open under it. Replaces any toast
 * already shown, and stays until closed. */
export function toast(msg: string) {
  if (!host) {
    host = document.createElement('div')
    host.setAttribute('role', 'status')
    host.setAttribute('aria-live', 'polite')
    host.dataset.testid = 'toast'
    Object.assign(host.style, {
      position: 'fixed', left: '50%', bottom: '24px', transform: 'translateX(-50%)', zIndex: '100',
      width: 'max-content', maxWidth: 'min(560px, calc(100% - 32px))',
      display: 'flex', alignItems: 'flex-start', gap: '14px',
      background: '#17162B', color: '#fff', borderRadius: '14px', padding: '12px 14px 12px 18px',
      fontFamily: 'var(--font)', fontSize: '13.5px', lineHeight: '1.5', boxShadow: 'var(--sh-toast)',
      animation: 'fadeIn .18s ease both',
    } satisfies Partial<CSSStyleDeclaration>)
  }
  const h = host
  h.replaceChildren()
  const t = document.createElement('span')
  t.style.flex = '1'
  t.textContent = msg
  const x = document.createElement('button')
  x.type = 'button'
  x.setAttribute('aria-label', 'Stäng')
  x.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>'
  Object.assign(x.style, { border: '0', background: 'none', color: '#D4D4D8', cursor: 'pointer', padding: '2px', flex: 'none', display: 'flex' })
  x.onclick = () => h.remove()
  h.append(t, x)
  document.body.appendChild(h)
}
