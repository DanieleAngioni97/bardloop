/** Swipe orizzontale a due dita sul trackpad: Indietro e Avanti dell'app, come in un browser. */

export type StatoSwipe = { accumulo: number; ultimo: number; scattato: boolean }
export type EsitoSwipe = { stato: StatoSwipe; azione: 'indietro' | 'avanti' | null }
export type EventoRotella = { dx: number; dy: number; t: number }

/** Un elemento della catena che va dal bersaglio alla radice, con le misure che servono. */
export type NodoScorrimento = {
  overflowX: string
  scrollLeft: number
  scrollWidth: number
  clientWidth: number
  marcato: boolean
}

export const inizioSwipe = (): StatoSwipe => ({ accumulo: 0, ultimo: -Infinity, scattato: false })

/** Il gesto in corso non è dell'app (lo gestisce un elemento, o c'è Ctrl/Cmd), o ha già fatto il suo
 * scatto: niente altri scatti fino alla pausa. Dopo un'azione lenta (la conferma delle modifiche non
 * salvate) `t` è l'ora a cui è finita, non quella dell'evento: l'inerzia che segue non riparte. */
export const rifiutaGesto = (t: number): StatoSwipe => ({ accumulo: 0, ultimo: t, scattato: true })

/** Somma dei movimenti orizzontali, in pixel, oltre la quale il gesto è deciso. */
export const SOGLIA_PX = 100
/** Senza eventi per tanto, il gesto è finito (anche l'inerzia del trackpad). */
export const PAUSA_MS = 300
/** Il movimento orizzontale deve superare quello verticale di questo fattore. */
const DOMINANZA = 1.5

/**
 * Accumula gli eventi `wheel` di un gesto e dice quando scatta. Rotella negativa
 * (dita verso destra) = indietro, positiva = avanti. Scatta una volta per gesto:
 * poi blocca finché non passano PAUSA_MS senza eventi.
 */
export function passoSwipe(stato: StatoSwipe, e: EventoRotella): EsitoSwipe {
  const nuovo = e.t - stato.ultimo > PAUSA_MS
  // l'orologio del gesto non torna indietro: un evento rimasto in coda (finestra di conferma aperta)
  // porta l'ora in cui è nato, e non deve far sembrare lunga una pausa che non c'è stata
  const ultimo = Math.max(stato.ultimo, e.t)
  const base: StatoSwipe = nuovo ? { accumulo: 0, ultimo, scattato: false } : { ...stato, ultimo }
  if (base.scattato) return { stato: base, azione: null }
  if (Math.abs(e.dx) <= Math.abs(e.dy) * DOMINANZA) return { stato: { ...base, accumulo: 0 }, azione: null }
  const controcorrente = base.accumulo !== 0 && Math.sign(base.accumulo) !== Math.sign(e.dx)
  const accumulo = (controcorrente ? 0 : base.accumulo) + e.dx
  if (Math.abs(accumulo) < SOGLIA_PX) return { stato: { ...base, accumulo }, azione: null }
  return { stato: { ...base, accumulo: 0, scattato: true }, azione: accumulo < 0 ? 'indietro' : 'avanti' }
}

/**
 * Vero se l'elemento sotto il puntatore o un suo antenato gestisce da sé il movimento
 * orizzontale: è marcato (`data-senza-swipe`) oppure ha overflow-x e può ancora
 * scorrere nella direzione del gesto. `catena` va dal bersaglio verso la radice.
 */
export function puoScorrere(catena: NodoScorrimento[], dx: number): boolean {
  return catena.some((n) => {
    if (n.marcato) return true
    if (n.overflowX !== 'auto' && n.overflowX !== 'scroll') return false
    const massimo = n.scrollWidth - n.clientWidth
    if (massimo <= 0) return false
    return dx < 0 ? n.scrollLeft > 0 : n.scrollLeft < massimo - 1
  })
}
