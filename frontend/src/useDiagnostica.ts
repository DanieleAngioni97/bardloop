import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'
import type { Diagnostica } from './lib/diagnostica'
import { ultimaRichiesta } from './lib/ultima-richiesta'

export type LetturaDiagnostica = {
  dati: Diagnostica | null
  errore: string | null
  inCorso: boolean
  /** Rilegge la diagnostica; finisce quando la risposta è arrivata. */
  aggiorna: () => Promise<void>
}

/**
 * La diagnostica del motore, letta all'apertura e a ogni `aggiorna`. Sta in un hook perché la
 * usano due blocchi delle Impostazioni: il testo per chi aiuta e l'avviso sulla frequenza
 * accanto ai controlli dell'audio di Pd. Il server chiede a Pd i dispositivi a ogni lettura, quindi
 * una sola. Conta solo la risposta dell'ultima richiesta: una più vecchia, arrivata in ritardo,
 * non sovrascrive i dati né spegne "Aggiorno…".
 */
export function useDiagnostica(): LetturaDiagnostica {
  const [dati, setDati] = useState<Diagnostica | null>(null)
  const [errore, setErrore] = useState<string | null>(null)
  // alla prima lettura `inCorso` è già vero: lo stato cambia solo quando arriva la risposta
  const [inCorso, setInCorso] = useState(true)
  const ultima = useRef(ultimaRichiesta())

  const leggi = useCallback(
    () =>
      ultima.current.leggi(() => api.diagnostica(), {
        riuscita: (nuovi) => {
          setDati(nuovi)
          setErrore(null)
        },
        fallita: (e) => setErrore(e.message),
        finita: () => setInCorso(false),
      }),
    [],
  )

  useEffect(() => {
    const lettura = ultima.current
    void leggi()
    return () => lettura.annulla()
  }, [leggi])

  const aggiorna = useCallback(() => {
    setInCorso(true)
    return leggi()
  }, [leggi])

  return { dati, errore, inCorso, aggiorna }
}
