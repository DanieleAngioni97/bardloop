import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { dentroLaFinestra, VOCI_MENU, voceDopoTasto, voceIniziale, type Punto } from '../lib/menu'

/** Chiusa, aperta dal pulsante "⋯" (sotto di esso) o dal tasto destro (al puntatore). */
export type Apertura = null | 'pulsante' | Punto

type Props = {
  etichetta: string
  apertura: Apertura
  onApertura: (apertura: Apertura) => void
  /** Senza il pulsante «⋯»: la tendina si apre solo dal tasto destro, dal punto che il chiamante sceglie */
  senzaPulsante?: boolean
  /** Classi in più per la tendina, per chi ne cambia l'aspetto (il menu di un suono della soundboard) */
  classe?: string
  children: ReactNode
}

/** La tendina delle azioni di un elemento: stesso contenuto dal pulsante "⋯" e dal tasto destro. */
export function MenuAzioni({ etichetta, apertura, onApertura, senzaPulsante = false, classe, children }: Props) {
  const radice = useRef<HTMLDivElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const pulsante = useRef<HTMLButtonElement>(null)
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

  // chi aveva il fuoco all'apertura lo riprende alla chiusura (se nel frattempo il fuoco non è andato altrove);
  // va prima dell'effetto che sposta il fuoco sulla tendina, altrimenti ricorderebbe la tendina
  const aperta = apertura !== null
  const dalPulsante = apertura === 'pulsante'
  useEffect(() => {
    if (!aperta) return
    const prima = dalPulsante ? pulsante.current : (document.activeElement as HTMLElement | null)
    return () => {
      const adesso = document.activeElement
      if (prima?.isConnected && (!adesso || adesso === document.body)) prima.focus()
    }
  }, [aperta, dalPulsante])

  // la tendina aperta (dal pulsante o al puntatore) manda il fuoco sulla prima voce attivabile: da lì si naviga con le frecce.
  // Al puntatore si aspetta la posizione, perché prima la tendina è nascosta e non può prendere il fuoco.
  const pronta = dalPulsante || posizione !== null
  useEffect(() => {
    if (!aperta || !pronta) return
    const voci = vociDi(menu.current)
    const prima = voceIniziale(voci.map(statoVoce))
    if (prima !== null) voci[prima].focus()
  }, [aperta, pronta, posizione])

  // frecce, Home e Fine muovono il fuoco tra le voci; le spente con aria-disabled restano raggiungibili (se ne legge il motivo)
  // ma non si attivano; Invio e Spazio attivano le altre come ogni pulsante
  const navigaConTastiera = (e: React.KeyboardEvent) => {
    const voci = vociDi(menu.current)
    const prossima = voceDopoTasto(
      e.key,
      voci.indexOf(document.activeElement as HTMLElement),
      voci.map((v) => !(v as HTMLButtonElement).disabled),
    )
    if (prossima === null) return
    e.preventDefault()
    voci[prossima].focus()
  }

  const alPuntatore = apertura !== null && apertura !== 'pulsante'
  // Il clic su una voce chiude la tendina; l'azione la fa la voce stessa.
  const chiudiDopoVoce = (e: React.MouseEvent) => {
    if ((e.target as HTMLElement).closest(VOCI_MENU)) onApertura(null)
  }
  // una voce spenta con aria-disabled non fa niente e non chiude la tendina: il motivo resta leggibile
  const bloccaVoceSpenta = (e: React.MouseEvent) => {
    const voce = (e.target as HTMLElement).closest(VOCI_MENU)
    if (voce?.getAttribute('aria-disabled') === 'true') {
      e.preventDefault()
      e.stopPropagation()
    }
  }

  return (
    <div className="menu-azioni" ref={radice}>
      {!senzaPulsante && (
        <button
          ref={pulsante}
          className="icona"
          aria-label={etichetta}
          aria-haspopup="menu"
          aria-expanded={apertura !== null}
          onClick={() => onApertura(apertura ? null : 'pulsante')}
        >
          ⋯
        </button>
      )}
      {apertura && (
        <div
          ref={menu}
          className={`menu ${alPuntatore ? 'al-puntatore' : ''}${classe ? ` ${classe}` : ''}`}
          role="menu"
          aria-label={etichetta}
          style={alPuntatore ? { left: posizione?.x ?? apertura.x, top: posizione?.y ?? apertura.y, visibility: posizione ? undefined : 'hidden' } : undefined}
          onClickCapture={bloccaVoceSpenta}
          onClick={chiudiDopoVoce}
          onKeyDown={navigaConTastiera}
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

/** Le voci della tendina, non quelle di un sottomenu annidato: quelle le muove il sottomenu stesso. */
const vociDi = (menu: HTMLElement | null) =>
  Array.from(menu?.querySelectorAll<HTMLElement>(VOCI_MENU) ?? []).filter((v) => v.closest('[role="menu"]') === menu)

const statoVoce = (v: HTMLElement) => ({ disabled: (v as HTMLButtonElement).disabled, ariaDisabled: v.getAttribute('aria-disabled') })
