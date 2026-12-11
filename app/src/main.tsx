import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/global.css'
import App from './app/App'
import { API, listProjects } from './projects'
import { useStore } from './state/store'
import { flush } from './state/sync'

if (API) {
  listProjects().then((ps) => useStore.setState({ added: ps.map((p) => p.id) }), (e) => console.warn('project list', e))
  void flush()
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
