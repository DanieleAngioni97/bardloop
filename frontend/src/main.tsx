import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { predefiniti } from './lib/predefiniti'
import { preferenze } from './lib/preferenze'

// preferenze e predefiniti arrivano dal server prima del primo disegno: i componenti li leggono subito
void Promise.all([preferenze.carica(), predefiniti.carica()]).then(() =>
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  ),
)
