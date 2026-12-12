import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/global.css'
import App from './app/App'
import { API } from './projects'
import { flush } from './state/sync'
import { refreshProjects } from './app/readings'

if (API) {
  refreshProjects().catch((e) => console.warn('project list', e))
  void flush()
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
