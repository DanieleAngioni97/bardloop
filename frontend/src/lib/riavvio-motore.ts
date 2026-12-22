export type StatoMotore = 'attivo' | 'avvio' | 'spento' | 'errore'

export type RiavvioAutomatico = {
  /** Comunica lo stato attuale del motore. */
  imposta: (stato: StatoMotore) => void
  /** La finestra torna in primo piano: riavvia il motore se serve. */
  alRitorno: () => void
  /** Il tentativo automatico è già stato fatto per l'errore in corso. */
  provato: () => boolean
}

/**
 * Un solo tentativo di riavvio per ogni ingresso nello stato di errore.
 * Il flag si azzera quando il motore torna «attivo» o «spento»; il passaggio per «avvio»
 * (causato dal tentativo stesso) non lo azzera, altrimenti un errore permanente
 * riavvierebbe Pd a ogni ritorno nella finestra.
 */
export function creaRiavvioAutomatico(riavvia: () => Promise<unknown>): RiavvioAutomatico {
  let stato: StatoMotore = 'attivo'
  let tentato = false
  let inVolo = false

  return {
    imposta: (nuovo) => {
      stato = nuovo
      if (nuovo === 'attivo' || nuovo === 'spento') tentato = false
    },
    alRitorno: () => {
      if (stato !== 'errore' || tentato || inVolo) return
      tentato = true
      inVolo = true
      // se fallisce resta il banner: l'esito arriva dallo stato del motore
      void riavvia()
        .catch(() => {})
        .finally(() => {
          inVolo = false
        })
    },
    provato: () => tentato,
  }
}

/** Chiama `alRitorno` quando la finestra prende il focus o la pagina torna visibile. */
export function ascoltaRitorno(finestra: Window, documento: Document, alRitorno: () => void): () => void {
  const alFocus = () => alRitorno()
  const allaVisibilita = () => {
    if (documento.visibilityState === 'visible') alRitorno()
  }
  finestra.addEventListener('focus', alFocus)
  documento.addEventListener('visibilitychange', allaVisibilita)
  return () => {
    finestra.removeEventListener('focus', alFocus)
    documento.removeEventListener('visibilitychange', allaVisibilita)
  }
}
