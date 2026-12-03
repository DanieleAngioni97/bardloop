import { useId } from 'react'

// Geometria del logo (public/favicon.svg): onda da x 22 a 78, lunghezza d'onda 28, barra sotto.
const LUNGHEZZA = 28
const CRESTE = 't14 0 '.repeat(5)

type Props = { etichetta: string; grande?: boolean }

/** Attesa: l'onda del logo scorre sopra la barra. Ferma se il sistema chiede meno movimento. */
export function Onda({ etichetta, grande = false }: Props) {
  const ritaglio = useId()
  return (
    <span className={`onda-attesa ${grande ? 'grande' : ''}`} role="status" aria-label={etichetta} title={etichetta}>
      <svg viewBox="16 24 68 56" aria-hidden="true">
        <clipPath id={ritaglio}>
          <rect x="19" y="24" width="62" height="40" />
        </clipPath>
        <g clipPath={`url(#${ritaglio})`}>
          <path
            className="cresta"
            d={`M${22 - LUNGHEZZA} 48 q7 -18 14 0 ${CRESTE}`}
            fill="none"
            stroke="#5fc7c0"
            strokeWidth="6"
            strokeLinecap="round"
          />
        </g>
        <rect x="22" y="66" width="56" height="9" rx="4.5" fill="#e8e6e1" />
      </svg>
    </span>
  )
}
