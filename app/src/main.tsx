import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { flushSync } from 'react-dom'
import LogIn from './screens/LogIn'
import './styles/global.css'
import App from './app/App'
import { API, SIGNED_OUT, bindSession, leave } from './projects'
import { flush, useSync } from './state/sync'
import { forgetProjects } from './state/store'
import { takePending } from './project/Kallpanel/bus'
import { useShellUi } from './app/ui'
import { loadProjects, refreshProjects, useReadings } from './app/readings'
import { loadMe, useMe, type Me } from './app/me'

const root = createRoot(document.getElementById('root')!)
const show = () => root.render(<StrictMode><App /></StrictMode>)

function expired() {
  const { me, draft } = useMe.getState()
  const { outbox } = useSync.getState()
  if (!me?.id || (!draft && !outbox.length)) return leave('/logga-in')
  const back = location.pathname + location.search + location.hash
  const resume = async (fresh: Me) => {
    if (!fresh.session || fresh.id !== me.id) return leave('/projekt')
    bindSession(fresh.session, expired)
    if (await loadMe(expired) !== 200) throw new Error()
    const projects = await refreshProjects()
    if (!projects) throw new Error()
    const editable = (slug: string, run: string) => projects.some(p => p.id === slug && p.run_id === run &&
      (p.role === 'editor' || p.role === 'owner'))
    if (draft && editable(draft.slug, draft.run)) useMe.setState({ draft })
    useSync.setState({ outbox: outbox.filter(p => p.by === fresh.id && editable(p.slug, p.change.run_id)) })
    if (!useMe.getState().draft && !useSync.getState().outbox.length) return leave('/projekt')
    history.replaceState(null, '', back)
    show()
    void flush()
  }
  history.replaceState(null, '', '/logga-in')
  document.title = 'estim'
  flushSync(() => root.render(<LogIn resume={resume} />))
  useSync.setState(useSync.getInitialState())
  useMe.setState(useMe.getInitialState())
  useReadings.setState(useReadings.getInitialState())
  forgetProjects()
  useShellUi.setState(useShellUi.getInitialState())
  takePending()
}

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
  void loadMe(expired).then((status) => {
    if (status === 401) return
    if (status !== 200) {
      document.getElementById('root')!.textContent = 'Det gick inte att kontrollera inloggningen. Ladda om sidan.'
      return
    }
    void loadProjects()
    show()
    void flush()
  })
}
