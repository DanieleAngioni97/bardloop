import { prossimaRipetizione, testiRipetizione, type Ripeti } from '../lib/ripeti'

type Props = {
  modo: Ripeti
  azione: (nome: string, corpo?: unknown) => void
  /** La scorciatoia, scritta per il sistema in uso: finisce nel tooltip. */
  tasto?: string
}

/** Le due frecce che si inseguono; con la ripetizione del brano, un 1 al centro. */
function IconaRipeti({ uno }: { uno: boolean }) {
  return (
    <svg
      viewBox="0 0 20 20"
      width="18"
      height="18"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M4 9V8a2 2 0 0 1 2-2h9M12.5 3.5 15 6l-2.5 2.5" />
      <path d="M16 11v1a2 2 0 0 1-2 2H5M7.5 11.5 5 14l2.5 2.5" />
      {uno && <path data-uno="" d="M9 9.4l1.3-.9v4" strokeWidth="1.4" />}
    </svg>
  )
}

/** Spenta, ripeti coda, ripeti brano: un solo pulsante che gira in tondo. */
export function PulsanteRipeti({ modo, azione, tasto }: Props) {
  const testi = testiRipetizione(modo)
  return (
    <button
      className="icona ripeti"
      aria-label={testi.stato}
      aria-pressed={modo !== 'off'}
      title={tasto ? `${testi.clic} (${tasto})` : testi.clic}
      onClick={() => azione('ripeti', { modo: prossimaRipetizione(modo) })}
    >
      <IconaRipeti uno={modo === 'track'} />
    </button>
  )
}
