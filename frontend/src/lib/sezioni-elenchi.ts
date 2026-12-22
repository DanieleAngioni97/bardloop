/** Mostrare o nascondere i riquadri delle sezioni sotto i brani adaptive, per tutti gli elenchi insieme. */

export const CHIAVE_SEZIONI = 'sezioni-elenchi'

type Archivio = { leggi: (chiave: string) => string | null; scrivi: (chiave: string, valore: string) => void }

/** La prima riga visibile e dove sta rispetto alla cima dell'area che scorre. */
export type Ancora = { indice: number; distanza: number }

export function ancoraVisibile(righe: { top: number; bottom: number }[], cima: number): Ancora | null {
  const indice = righe.findIndex((r) => r.bottom > cima)
  return indice < 0 ? null : { indice, distanza: righe[indice].top - cima }
}

/** Di quanto scorrere perché l'ancora torni dov'era: positivo = verso il basso. */
export function scorrimentoPerAncora(ancora: Ancora, topAttuale: number, cima: number): number {
  return topAttuale - cima - ancora.distanza
}

/**
 * La scelta sta nelle preferenze (`si` / `no`) e vale per ogni elenco di brani; senza scelta le sezioni si
 * vedono. Il pulsante dell'intestazione e la scorciatoia cambiano lo stesso valore, e gli elenchi aperti
 * lo seguono con `iscriviti`. `primaDelCambio` avvisa mentre il valore è ancora quello vecchio: serve
 * a misurare la pagina prima che cambi.
 */
export function creaSezioniElenchi(archivio: Archivio) {
  const dopo = new Set<() => void>()
  const prima = new Set<() => void>()
  const visibili = () => archivio.leggi(CHIAVE_SEZIONI) !== 'no'
  const imposta = (valore: boolean) => {
    if (valore === visibili()) return
    for (const ascolta of prima) ascolta()
    archivio.scrivi(CHIAVE_SEZIONI, valore ? 'si' : 'no')
    for (const ascolta of dopo) ascolta()
  }
  const iscrivi = (insieme: Set<() => void>) => (ascolta: () => void) => {
    insieme.add(ascolta)
    return () => void insieme.delete(ascolta)
  }
  return {
    visibili,
    imposta,
    alterna: () => imposta(!visibili()),
    iscriviti: iscrivi(dopo),
    primaDelCambio: iscrivi(prima),
  }
}
