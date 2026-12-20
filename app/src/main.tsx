import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/global.css'
import App from './app/App'
import { API, SIGNED_OUT } from './projects'
import { flush } from './state/sync'
import { forgetProjects } from './state/store'
import { refreshProjects } from './app/readings'
import { loadMe } from './app/me'

const show = () => createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)

// With the backend, the log-in screens start with nothing of a project in this browser, a page the browser kept from
// before a log-out is loaded anew, and every other page waits to know who is logged in: without a session it shows
// nothing and goes to log in.
if (!API) show()
else if (SIGNED_OUT.includes(location.pathname)) {
  forgetProjects()
  show()
} else {
  addEventListener('pagehide', () => { document.body.hidden = true })
  addEventListener('pageshow', (e) => { if (e.persisted) location.reload() })
  void loadMe().then((status) => {
    if (status === 401) return
    if (status !== 200) {
      document.getElementById('root')!.textContent = 'Det gick inte att kontrollera inloggningen. Ladda om sidan.'
      return
    }
    refreshProjects().catch((e) => console.warn('project list', e))
    show()
    void flush()
  })
}
