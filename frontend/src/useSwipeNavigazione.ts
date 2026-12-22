import { useEffect, useRef } from 'react'
import { inizioSwipe, passoSwipe, puoScorrere, rifiutaGesto, type NodoScorrimento } from './lib/swipe'

/** Attributo per gli elementi che usano da sé la rotella orizzontale (onda, mappe…): lì lo swipe non scatta. */
export const ATTRIBUTO_SENZA_SWIPE = 'data-senza-swipe'

const PIXEL_PER_RIGA = 16

/** Gli elementi dal bersaglio alla radice, con le misure di scorrimento orizzontale. */
function catenaDa(bersaglio: EventTarget | null): NodoScorrimento[] {
  const catena: NodoScorrimento[] = []
  for (let el = bersaglio instanceof Element ? bersaglio : null; el; el = el.parentElement) {
    catena.push({
      overflowX: getComputedStyle(el).overflowX,
      scrollLeft: el.scrollLeft,
      scrollWidth: el.scrollWidth,
      clientWidth: el.clientWidth,
      marcato: el.hasAttribute(ATTRIBUTO_SENZA_SWIPE),
    })
  }
  return catena
}

/**
 * Swipe orizzontale a due dita sul trackpad (rotella con deltaX): verso destra torna
 * indietro, verso sinistra va avanti, come nel browser. Non scatta con Ctrl/Cmd (zoom)
 * né se un elemento ha già gestito la rotella (preventDefault), né sopra elementi che
 * scorrono in orizzontale o sono marcati con ATTRIBUTO_SENZA_SWIPE.
 */
export function useSwipeNavigazione(vai: (verso: 'indietro' | 'avanti') => void) {
  const ultimo = useRef(vai)
  useEffect(() => {
    ultimo.current = vai
  }, [vai])

  useEffect(() => {
    let stato = inizioSwipe()
    const rotella = (e: WheelEvent) => {
      const t = e.timeStamp
      if (e.deltaX === 0) return
      const unita = e.deltaMode === WheelEvent.DOM_DELTA_LINE ? PIXEL_PER_RIGA : 1
      const dx = e.deltaX * unita
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || puoScorrere(catenaDa(e.target), dx)) {
        stato = rifiutaGesto(t)
        return
      }
      const esito = passoSwipe(stato, { dx, dy: e.deltaY * unita, t })
      stato = esito.stato
      if (esito.azione) {
        ultimo.current(esito.azione)
        // l'azione può aver aperto una conferma e bloccato la pagina per secondi: l'inerzia del trackpad
        // che arriva dopo è ancora lo stesso gesto, e la pausa si conta da adesso
        stato = rifiutaGesto(performance.now())
      }
    }
    window.addEventListener('wheel', rotella, { passive: true })
    return () => window.removeEventListener('wheel', rotella)
  }, [])
}
