import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { applicaTema } from './temi-caricati'
import { caricaEstensioni } from './estensioni-caricate'
import { predefiniti } from './lib/predefiniti'
import { scelteIniziali } from './lib/temi'
import { preferenze } from './lib/preferenze'

// Il server scrive il tema salvato sull'elemento <html> (src/lettore/api/index_page.py), quindi il
// primo disegno ha già i suoi colori; qui si applica subito, per il tema personale, che si ricava
// dai tre colori. Il tema poi non si toglie e rimette: scriviTema tocca solo ciò che cambia.
const iniziali = scelteIniziali(document.documentElement)
if (iniziali) applicaTema(iniziali)

// preferenze, predefiniti ed estensioni arrivano prima del primo disegno: i componenti li leggono subito.
void Promise.all([preferenze.carica(), predefiniti.carica(), caricaEstensioni()]).then(() => {
  applicaTema(predefiniti.valori())
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
})
