import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { dentroLaFinestra, type Punto } from '../lib/menu'

/** Chiusa, aperta dal pulsante "⋯" (sotto di esso) o dal tasto destro (al puntatore). */
export type Apertura = null | 'pulsante' | Punto

type Props = {
  etichetta: string
  apertura: Apertura
  onApertura: (apertura: Apertura) => void
  children: ReactNode
}

/** La tendina delle azioni di un elemento: stesso contenuto dal pulsante "⋯" e dal tasto destro. */
export function MenuAzioni({ etichetta, apertura, onApertura, children }: Props) {
  const radice = useRef<HTMLDivElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const [posizione, setPosizione] = useState<Punto | null>(null)

  useEffect(() => {
    if (!apertura) return
    const fuori = (e: PointerEvent) => {
      if (!radice.current?.contains(e.target as Node)) onApertura(null)
    }
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onApertura(null)
    }
    document.addEventListener('pointerdown', fuori)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', fuori)
      document.removeEventListener('keydown', esc)
    }
  }, [apertura, onApertura])

  // misura la tendina prima di mostrarla: vicino ai bordi si apre verso l'interno
  useLayoutEffect(() => {
    if (!apertura || apertura === 'pulsante' || !menu.current) {
      setPosizione(null)
      return
    }
    const { width, height } = menu.current.getBoundingClientRect()
    setPosizione(
      dentroLaFinestra(
        apertura,
        { larghezza: width, altezza: height },
        { larghezza: window.innerWidth, altezza: window.innerHeight },
      ),
    )
  }, [apertura])

  const alPuntatore = apertura !== null && apertura !== 'pulsante'
  // Il clic su una voce chiude la tendina; l'azione la fa la voce stessa.
  const chiudiDopoVoce = (e: React.MouseEvent) => {
    if ((e.target as HTMLElement).closest('[role="menuitem"]')) onApertura(null)
  }

  return (
    <div className="menu-azioni" ref={radice}>
      <button
        className="icona"
        aria-label={etichetta}
        aria-haspopup="menu"
        aria-expanded={apertura !== null}
        onClick={() => onApertura(apertura ? null : 'pulsante')}
      >
        ⋯
      </button>
      {apertura && (
        <div
          ref={menu}
          className={`menu ${alPuntatore ? 'al-puntatore' : ''}`}
          role="menu"
          aria-label={etichetta}
          style={alPuntatore ? { left: posizione?.x ?? apertura.x, top: posizione?.y ?? apertura.y, visibility: posizione ? undefined : 'hidden' } : undefined}
          onClick={chiudiDopoVoce}
          onContextMenu={(e) => {
            e.preventDefault()
            e.stopPropagation()
          }}
        >
          {children}
        </div>
      )}
    </div>
  )
}
