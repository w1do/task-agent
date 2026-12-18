import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from '@/App'
import { getDictionary, getStoredLocale } from '@/i18n/locale'
import '@/index.css'

const container = document.getElementById('root')
if (!container) {
  throw new Error(getDictionary(getStoredLocale()).app.rootMissing)
}

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
