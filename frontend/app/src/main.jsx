import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { registerSW } from 'virtual:pwa-register'
import './index.css'
import App from './App.jsx'
import { installErrorMonitor } from './lib/errorMonitor.js'

const monitor = installErrorMonitor()
if (import.meta.hot) import.meta.hot.dispose(monitor.dispose)
registerSW({ immediate: true })

createRoot(document.getElementById('root'), { onUncaughtError: monitor.onUncaughtError }).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
