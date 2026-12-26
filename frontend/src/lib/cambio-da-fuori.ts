import { corrente, fai, type Cronologia } from './cronologia'

export const ETICHETTA_DA_FUORI = 'Scheda cambiata da fuori'

/** Stesso contenuto, anche se sono due oggetti diversi. */
export const uguali = <T>(a: T, b: T): boolean => JSON.stringify(a) === JSON.stringify(b)

/**
 * La scheda sul server è `trovata`; l'editor sa che l'ultima salvata (o letta) era `nota`.
 * Uguali: niente da fare (il proprio salvataggio, o un salvataggio senza differenze) → null.
 * Diverse: qualcun altro l'ha cambiata. `trovata` diventa una voce nuova della cronologia, sopra
 * la bozza com'è (modifiche non salvate comprese, raggiungibili con annulla); se la bozza è già
 * uguale a `trovata` la cronologia resta com'è.
 */
export function accogliDaFuori<T>(cronologia: Cronologia<T>, nota: T, trovata: T): Cronologia<T> | null {
  if (uguali(nota, trovata)) return null
  if (uguali(corrente(cronologia), trovata)) return cronologia
  return fai(cronologia, trovata, ETICHETTA_DA_FUORI)
}
