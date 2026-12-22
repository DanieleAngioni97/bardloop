/**
 * La selezione multipla delle righe di un elenco di brani, senza interfaccia. Lavora sulle posizioni delle righe,
 * mai sugli id: una playlist può avere lo stesso brano più volte.
 */

export type Selezione = {
  /** Le righe selezionate, in ordine crescente (cioè nell'ordine dell'elenco). */
  indici: number[]
  /** La riga da cui parte l'intervallo del prossimo Maiusc+clic. */
  ancora: number | null
}

export const NESSUNA: Selezione = { indici: [], ancora: null }

export type Modificatori = { mod: boolean; maiusc: boolean }

/** La selezione dopo un clic sulla riga `i`: semplice (solo quella), Cmd/Ctrl (aggiunge o toglie), Maiusc (intervallo). */
export function dopoClic(sel: Selezione, i: number, { mod, maiusc }: Modificatori): Selezione {
  const ordinati = (righe: Iterable<number>) => [...new Set(righe)].sort((a, b) => a - b)
  if (maiusc) {
    const ancora = sel.ancora ?? i
    const da = Math.min(ancora, i)
    const intervallo = Array.from({ length: Math.abs(i - ancora) + 1 }, (_, k) => da + k)
    return { indici: ordinati(mod ? [...sel.indici, ...intervallo] : intervallo), ancora }
  }
  if (mod) {
    const presente = sel.indici.includes(i)
    return { indici: ordinati(presente ? sel.indici.filter((k) => k !== i) : [...sel.indici, i]), ancora: i }
  }
  return { indici: [i], ancora: i }
}
