import { createContext, useContext } from 'react'
import type { Ascolto } from './lib/anteprima'
import type { Pagina } from './lib/navigazione'

/** Quello che ogni vista può chiedere all'app: suonare, andare a una pagina, aprire una scheda. */
export type Comandi = {
  /** Chi ha bisogno dell'ordine (più brani in coda) aspetta la risposta; gli errori sono già mostrati come avviso. */
  azione: (nome: string, corpo?: unknown) => void | Promise<void>
  vai: (pagina: Pagina) => void
  apriScheda: (id: string) => void
  avviso: (testo: string) => void
  branoCorrente: string | null
  suona: boolean
  ascolto: Ascolto
}

export const ComandiContesto = createContext<Comandi | null>(null)

export function useComandi(): Comandi {
  const comandi = useContext(ComandiContesto)
  if (!comandi) throw new Error('useComandi fuori da ComandiContesto')
  return comandi
}
