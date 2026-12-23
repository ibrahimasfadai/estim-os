import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { StartupFailed, StartupWait } from './screens/LogIn'
import './styles/global.css'
import App from './app/App'
import { REFUSED, SIGNED_OUT, leave, logInHere } from './projects'
import { forgetProjects } from './state/store'
import { loadProjects } from './app/readings'
import { loadMe } from './app/me'
import { toast } from './export/download'

const root = createRoot(document.getElementById('root')!)
const show = () => root.render(<StrictMode><App /></StrictMode>)

// The log-in screens start with nothing of a project in this browser, a page the browser kept from
// before a log-out is loaded anew, and every other page shows only the still mark until it knows who is logged in:
// without a session it goes to log in.
if (SIGNED_OUT.includes(location.pathname)) {
  forgetProjects()
  show()
} else {
  addEventListener('pagehide', () => { document.body.hidden = true })
  addEventListener('pageshow', (e) => { if (e.persisted) location.reload() })
  const refused = sessionStorage.getItem(REFUSED)
  sessionStorage.removeItem(REFUSED)
  root.render(<StartupWait />)
  void loadMe(() => leave(logInHere())).catch(() => 0).then((status) => {
    if (status === 401) return
    if (status !== 200) return root.render(<StartupFailed />)
    void loadProjects()
    show()
    if (refused) toast('Du har inte åtkomst till projektet.')
  })
}
