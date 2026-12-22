import { useState } from 'react'

type Props = {
  etichetta: string
  valore: number
  min: number
  max: number
  passo: number
  /** Come si scrive il valore accanto al cursore */
  scrivi: (v: number) => string
  /** Il valore finale, quando si lascia il cursore: un solo passo nella cronologia, non cento */
  onCambia: (v: number) => void
}

/** Un cursore che mostra il valore mentre lo si trascina e lo consegna solo al rilascio. */
export function CursoreRilascio({ etichetta, valore, min, max, passo, scrivi, onCambia }: Props) {
  const [mentre, setMentre] = useState<number | null>(null)
  const consegna = () => {
    if (mentre !== null && mentre !== valore) onCambia(mentre)
    setMentre(null)
  }
  const mostrato = mentre ?? valore
  return (
    <label className="ispettore-campo">
      {etichetta}
      <span className="riga-cursore">
        <input
          type="range"
          min={min}
          max={max}
          step={passo}
          value={mostrato}
          onChange={(e) => setMentre(Number(e.target.value))}
          onPointerUp={consegna}
          onKeyUp={consegna}
          onBlur={consegna}
        />
        <output className="valore">{scrivi(mostrato)}</output>
      </span>
    </label>
  )
}
