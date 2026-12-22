/**
 * Il riordino a mano dei brani di una playlist, senza interfaccia. Lavora sempre sulle posizioni, mai sugli id:
 * una playlist può contenere lo stesso brano più volte, e va spostata la riga che si è presa, non la prima uguale.
 */
import type { Playlist } from '../api'

/** Un rettangolo verticale: basta per sapere sopra quale riga cade il puntatore. */
export type Fascia = { top: number; bottom: number }

/** La lista con l'elemento in posizione `da` portato alla posizione finale `a`; la stessa lista se non cambia niente. */
export function sposta<T>(lista: T[], da: number, a: number): T[] {
  const dentro = (i: number) => Number.isInteger(i) && i >= 0 && i < lista.length
  if (da === a || !dentro(da) || !dentro(a)) return lista
  const nuova = [...lista]
  const [preso] = nuova.splice(da, 1)
  nuova.splice(a, 0, preso)
  return nuova
}

/**
 * Il posto (0 = in cima, n = in fondo) in cui cade il rilascio: prima della prima riga di cui il puntatore
 * non ha ancora superato la metà. Le righe sono nell'ordine dello schermo.
 */
export function postoDiRilascio(y: number, righe: Fascia[]): number {
  const trovata = righe.findIndex((r) => y < (r.top + r.bottom) / 2)
  return trovata === -1 ? righe.length : trovata
}

/** Dove finisce l'elemento preso in `da` se lo si lascia nel `posto` (prima della riga `posto`). */
export function indiceFinale(da: number, posto: number): number {
  return posto > da ? posto - 1 : posto
}

/**
 * Per ogni brano visibile, la sua posizione in `reali`. I brani che la playlist ricorda ma la libreria non ha più
 * non compaiono nell'elenco: le posizioni reali saltano.
 */
export function indiciReali(reali: string[], visibili: string[]): number[] {
  const indici: number[] = []
  reali.forEach((id, k) => {
    if (indici.length < visibili.length && id === visibili[indici.length]) indici.push(k)
  })
  return indici
}

/**
 * La playlist dopo lo spostamento della riga visibile `da` alla posizione visibile `a`; null se non cambia niente.
 * I brani non più in libreria restano nella playlist: il riordino non li butta via.
 */
export function playlistSpostata(p: Playlist, visibili: string[], da: number, a: number): Playlist | null {
  const reali = indiciReali(p.brani, visibili)
  if (reali.length !== visibili.length || da === a || !(da in reali) || !(a in reali)) return null
  const brani = sposta(p.brani, reali[da], reali[a])
  return brani === p.brani ? null : { ...p, brani }
}
