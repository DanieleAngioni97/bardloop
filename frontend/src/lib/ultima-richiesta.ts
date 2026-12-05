export type UltimaRichiesta = {
  /** Lancia `richiesta`; il suo esito e la sua fine contano solo se è ancora l'ultima. */
  leggi: <T>(
    richiesta: () => Promise<T>,
    esiti: { riuscita: (valore: T) => void; fallita: (errore: Error) => void; finita: () => void },
  ) => Promise<void>
  /** Da chiamare allo smontaggio: nessuna risposta in volo viene più applicata. */
  annulla: () => void
}

/**
 * Letture ripetute della stessa risorsa: una risposta arrivata in ritardo non deve sovrascrivere
 * quella più recente né spegnere l'attesa di una richiesta ancora in corso.
 */
export function ultimaRichiesta(): UltimaRichiesta {
  let contatore = 0
  return {
    leggi: (richiesta, esiti) => {
      const mia = ++contatore
      const ancoraMia = () => mia === contatore
      return richiesta()
        .then(
          (valore) => {
            if (ancoraMia()) esiti.riuscita(valore)
          },
          (errore: Error) => {
            if (ancoraMia()) esiti.fallita(errore)
          },
        )
        .finally(() => {
          if (ancoraMia()) esiti.finita()
        })
    },
    annulla: () => {
      contatore++
    },
  }
}
