import type { StatoLettore } from '../api'

/** Lo stato del lettore senza la posizione, che cambia 20 volte al secondo. */
export type StatoLento = Omit<StatoLettore, 'posizione_s'>

/**
 * Lo stato che arriva dal WebSocket, diviso in due: la posizione, che cambia a ogni messaggio, e
 * tutto il resto, che resta lo stesso oggetto finché non cambia davvero. Per React: `iscriviStato`
 * e `iscriviPosizione` sono le due sottoscrizioni di `useSyncExternalStore`.
 */
export type PlayerStore = {
  stato: () => StatoLento | null
  posizione: () => number
  applica: (messaggio: StatoLettore) => void
  iscriviStato: (ascolta: () => void) => () => void
  iscriviPosizione: (ascolta: () => void) => () => void
}

type Json = unknown

function uguali(a: Json, b: Json): boolean {
  if (a === b) return true
  if (typeof a !== 'object' || typeof b !== 'object' || a === null || b === null) return false
  if (Array.isArray(a) !== Array.isArray(b)) return false
  const ka = Object.keys(a)
  if (ka.length !== Object.keys(b).length) return false
  return ka.every((k) => uguali((a as Record<string, Json>)[k], (b as Record<string, Json>)[k]))
}

/** `nuovo`, ma dove un pezzo è uguale a quello di `vecchio` resta il pezzo di `vecchio`. */
function condividi<T>(vecchio: Json, nuovo: T): T {
  if (vecchio === nuovo || uguali(vecchio, nuovo)) return vecchio as T
  if (typeof vecchio !== 'object' || vecchio === null || typeof nuovo !== 'object' || nuovo === null) return nuovo
  if (Array.isArray(vecchio) || Array.isArray(nuovo)) return nuovo
  const v = vecchio as Record<string, Json>
  const risultato: Record<string, Json> = {}
  for (const [chiave, valore] of Object.entries(nuovo)) risultato[chiave] = condividi(v[chiave], valore)
  return risultato as T
}

export function creaPlayerStore(): PlayerStore {
  let stato: StatoLento | null = null
  let posizione = 0
  const sullo = new Set<() => void>()
  const sulla = new Set<() => void>()
  const iscrivi = (gruppo: Set<() => void>) => (ascolta: () => void) => {
    gruppo.add(ascolta)
    return () => {
      gruppo.delete(ascolta)
    }
  }

  return {
    stato: () => stato,
    posizione: () => posizione,
    applica: (messaggio) => {
      const { posizione_s, ...resto } = messaggio
      const nuovo = condividi(stato, resto as StatoLento)
      const statoCambiato = nuovo !== stato
      const posizioneCambiata = posizione_s !== posizione
      stato = nuovo
      posizione = posizione_s
      // prima si aggiornano entrambi, poi si avvisa: chi legge vede sempre stato e posizione dello stesso messaggio
      if (statoCambiato) [...sullo].forEach((ascolta) => ascolta())
      if (posizioneCambiata) [...sulla].forEach((ascolta) => ascolta())
    },
    iscriviStato: iscrivi(sullo),
    iscriviPosizione: iscrivi(sulla),
  }
}
