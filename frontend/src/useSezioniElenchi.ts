import { useSyncExternalStore } from 'react'
import { preferenze } from './lib/preferenze'
import { creaSezioniElenchi } from './lib/sezioni-elenchi'

/** La scelta unica per tutti gli elenchi di brani: la cambiano il pulsante dell'intestazione e Mod+Maiusc+E. */
export const sezioniElenchi = creaSezioniElenchi(preferenze)

/** Le sezioni si vedono sotto i brani adaptive? L'elenco si ridisegna quando la scelta cambia. */
export function useSezioniVisibili(): boolean {
  return useSyncExternalStore(sezioniElenchi.iscriviti, sezioniElenchi.visibili, sezioniElenchi.visibili)
}
