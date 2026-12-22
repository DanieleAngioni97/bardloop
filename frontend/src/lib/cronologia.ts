/**
 * Cronologia dell'editor: annulla, ripeti e registro delle azioni dentro una sessione (Q11, Q22).
 * Immutabile: ogni funzione restituisce una cronologia nuova, o la stessa se non cambia niente.
 */

export const LIMITE_VOCI = 200

export type Voce<T> = {
  stato: T
  /** Come appare nel registro: «Spostato l'inizio di B» */
  etichetta: string
  /** Chi l'ha prodotta: un trascinamento o un campo; le modifiche dello stesso gesto si fondono */
  gesto: string | null
}

export type Cronologia<T> = {
  voci: Voce<T>[]
  indice: number
  /** L'ultima voce accetta ancora modifiche dello stesso gesto (falso dopo annulla e ripeti) */
  aperta: boolean
}

export function inizia<T>(stato: T, etichetta = 'Scheda aperta'): Cronologia<T> {
  return { voci: [{ stato, etichetta, gesto: null }], indice: 0, aperta: false }
}

export const corrente = <T>(c: Cronologia<T>): T => c.voci[c.indice].stato
export const puoAnnullare = <T>(c: Cronologia<T>): boolean => c.indice > 0
export const puoRipetere = <T>(c: Cronologia<T>): boolean => c.indice < c.voci.length - 1

export function fai<T>(c: Cronologia<T>, stato: T, etichetta: string, gesto: string | null = null): Cronologia<T> {
  if (stato === corrente(c)) return c
  const voce = { stato, etichetta, gesto }
  const ultima = c.voci[c.indice]
  if (c.aperta && gesto !== null && ultima.gesto === gesto && c.indice > 0) {
    return { voci: [...c.voci.slice(0, c.indice), voce], indice: c.indice, aperta: true }
  }
  const voci = [...c.voci.slice(0, c.indice + 1), voce].slice(-LIMITE_VOCI)
  return { voci, indice: voci.length - 1, aperta: gesto !== null }
}

export const annulla = <T>(c: Cronologia<T>): Cronologia<T> => vaiA(c, c.indice - 1)
export const ripeti = <T>(c: Cronologia<T>): Cronologia<T> => vaiA(c, c.indice + 1)

export function vaiA<T>(c: Cronologia<T>, indice: number): Cronologia<T> {
  if (indice < 0 || indice >= c.voci.length || indice === c.indice) return c
  return { ...c, indice, aperta: false }
}
