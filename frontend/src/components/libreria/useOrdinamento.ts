import { useState } from 'react'
import { ordinamentoDi, testoConOrdinamento, type Ordinamento } from '../../lib/ordina-brani'
import { preferenze } from '../../lib/preferenze'

/** Un solo testo nelle preferenze: l'ordinamento di ogni vista (brani, un album, una playlist…), per nome di vista. */
const CHIAVE = 'lettore.ordinamentoElenchi'

/**
 * L'ordinamento di un elenco di brani, ricordato per `vista`. Senza `vista` vale solo finché l'elenco è aperto.
 * Se la vista cambia (da una playlist a un'altra la pagina è la stessa), si rilegge quello della nuova.
 */
export function useOrdinamento(vista: string | undefined) {
  const ricordato = () => (vista ? ordinamentoDi(preferenze.leggi(CHIAVE), vista) : null)
  const [stato, setStato] = useState<{ vista: string | undefined; ordinamento: Ordinamento | null }>(() => ({
    vista,
    ordinamento: ricordato(),
  }))
  let ordinamento = stato.ordinamento
  if (stato.vista !== vista) {
    ordinamento = ricordato()
    setStato({ vista, ordinamento })
  }
  const imposta = (nuovo: Ordinamento | null) => {
    setStato({ vista, ordinamento: nuovo })
    if (vista) preferenze.scrivi(CHIAVE, testoConOrdinamento(preferenze.leggi(CHIAVE), vista, nuovo))
  }
  return { ordinamento, imposta }
}
