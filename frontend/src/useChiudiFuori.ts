import { useEffect, useLayoutEffect, useRef } from 'react'

/**
 * Un popup aperto si chiude con un clic fuori o con Esc, mai da solo. `dentro` dice cosa non è
 * «fuori»: il popup e il pulsante che lo apre (che lo chiude con il suo clic, non due volte).
 */
export function useChiudiFuori(aperto: boolean, chiudi: () => void, dentro: (el: Element) => boolean): void {
  // le funzioni cambiano a ogni disegno: si leggono da qui, così gli ascoltatori restano gli stessi
  const ultime = useRef({ chiudi, dentro })
  useLayoutEffect(() => {
    ultime.current = { chiudi, dentro }
  })

  useEffect(() => {
    if (!aperto) return
    const fuori = (e: PointerEvent) => {
      if (!(e.target instanceof Element) || !ultime.current.dentro(e.target)) ultime.current.chiudi()
    }
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') ultime.current.chiudi()
    }
    document.addEventListener('pointerdown', fuori)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', fuori)
      document.removeEventListener('keydown', esc)
    }
  }, [aperto])
}
