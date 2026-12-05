import { useEffect, useRef, useState } from 'react'
import { annulla, corrente, inizia, puoAnnullare, puoRipetere, ripeti, type Cronologia } from '../../lib/cronologia'
import { registra } from '../../lib/modifica-soundboard'
import { sostituisciCorrente } from '../../lib/pagina-soundboard'
import type { Soundboard } from '../../lib/soundboard'

export type StoriaBoard = {
  puoAnnullare: boolean
  puoRipetere: boolean
  /** La soundboard com'è adesso, anche tra due render: serve a chi aggiunge suoni dopo un'attesa */
  ora: () => Soundboard
  /** Ogni modifica passa da qui: un passo nella cronologia e il salvataggio */
  modifica: (nuova: Soundboard, etichetta: string) => void
  annulla: () => void
  ripristina: () => void
}

/**
 * Annulla e Ripristina della soundboard aperta. La soundboard sta nel provider (e sul server): qui
 * si tengono le sue istantanee. Ogni modifica passa da `modifica`; quello che torna dal server
 * (rimessa in ordine, o respinta) prende il posto dell'ultimo passo senza aggiungerne. Anche
 * annullare e ripristinare salvano con `salva`.
 */
export function useCronologiaBoard(tavola: Soundboard, salva: (t: Soundboard) => void): StoriaBoard {
  const [cr, setCr] = useState<Cronologia<Soundboard>>(() => inizia(tavola, 'Soundboard aperta'))
  // la cronologia di adesso, aggiornata subito: due modifiche nello stesso istante non si perdono
  const attuale = useRef(cr)

  useEffect(() => {
    attuale.current = sostituisciCorrente(attuale.current, tavola)
  }, [tavola])

  const vai = (nuova: Cronologia<Soundboard>) => {
    if (nuova === attuale.current) return
    attuale.current = nuova
    setCr(nuova)
    salva(corrente(nuova))
  }

  return {
    puoAnnullare: puoAnnullare(cr),
    puoRipetere: puoRipetere(cr),
    ora: () => corrente(attuale.current),
    modifica: (nuova, etichetta) => {
      const dopo = registra(attuale.current, nuova, etichetta)
      if (dopo === attuale.current) return
      attuale.current = dopo
      setCr(dopo)
      salva(nuova)
    },
    annulla: () => vai(annulla(attuale.current)),
    ripristina: () => vai(ripeti(attuale.current)),
  }
}
