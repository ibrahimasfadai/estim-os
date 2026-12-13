import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/global.css'
import App from './app/App'
import { API, SIGNED_OUT } from './projects'
import { flush } from './state/sync'
import { refreshProjects } from './app/readings'
import { loadMe } from './app/me'

if (API && !SIGNED_OUT.includes(location.pathname)) {
  refreshProjects().catch((e) => console.warn('project list', e))
  loadMe().catch((e) => console.warn('who is logged in', e))
  void flush()
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
