import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import { ascoltaRitorno, creaRiavvioAutomatico, type StatoMotore } from './lib/riavvio-motore'

/**
 * Con il motore in errore, al ritorno nella finestra prova a riavviarlo da sola, una volta
 * per errore. Restituisce true se il tentativo per l'errore in corso è già stato fatto.
 *
 * Con `LETTORE_MOTORE_SENZA_AUDIO=1` Pd parte comunque (solo senza scheda audio) e lo stato
 * resta «attivo»: il frontend non distingue quel caso e non serve, perché non va in errore.
 */
export function useRiavvioMotore(stato: StatoMotore): boolean {
  const automatico = useRef(creaRiavvioAutomatico(() => api.riavviaMotore()))
  const [provato, setProvato] = useState(false)

  useEffect(() => {
    automatico.current.imposta(stato)
    setProvato(automatico.current.provato())
  }, [stato])

  useEffect(
    () =>
      ascoltaRitorno(window, document, () => {
        automatico.current.alRitorno()
        setProvato(automatico.current.provato())
      }),
    [],
  )

  return provato
}
