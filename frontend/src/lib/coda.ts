import type { Passaggio, VoceCoda } from '../api'

export type VoceDellaCoda = { voce: VoceCoda; indice: number }

/** La coda divisa come su Spotify: quello che è già suonato, quello che suona, i prossimi. `indice` è il posto nella coda intera. */
export function sezioniCoda(coda: VoceCoda[], indiceCorrente: number) {
  const con = (voce: VoceCoda, indice: number): VoceDellaCoda => ({ voce, indice })
  const inCorso = indiceCorrente >= 0 && indiceCorrente < coda.length
  const dopo = inCorso ? indiceCorrente + 1 : indiceCorrente < 0 ? 0 : coda.length
  return {
    suonati: inCorso ? coda.slice(0, indiceCorrente).map(con) : [],
    corrente: inCorso ? con(coda[indiceCorrente], indiceCorrente) : null,
    prossimi: coda.slice(dopo).map((voce, i) => con(voce, dopo + i)),
  }
}

/** Quanti prossimi, dall'alto, non si spostano: il brano che sta già arrivando è come quello che suona. */
export function vociFisse(prossimi: VoceDellaCoda[], passaggio: Passaggio | null): number {
  return passaggio !== null && prossimi[0]?.voce.id === passaggio.brano ? 1 : 0
}
