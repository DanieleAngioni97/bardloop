import { useState } from 'react'

type Props = {
  valore: number
  min: number
  max: number
  step: number
  unita: string
  etichetta: string
  onSalva: (n: number) => void
  disabled?: boolean
}

/**
 * Un numero con la sua unità, salvato quando si esce dal campo o si preme Invio: scrivere «2,5» non
 * manda «2» e poi «2,5». Un valore fuori misura torna a quello di prima.
 */
export function CampoNumero({ valore, min, max, step, unita, etichetta, onSalva, disabled }: Props) {
  // quello che si sta scrivendo; null quando il campo mostra il valore salvato
  const [bozza, setBozza] = useState<string | null>(null)

  const conferma = () => {
    if (bozza === null) return
    setBozza(null)
    const n = Number(bozza.replace(',', '.'))
    if (bozza.trim() !== '' && Number.isFinite(n) && n >= min && n <= max && n !== valore) onSalva(n)
  }

  return (
    <label className="campo">
      <input
        type="number"
        inputMode="decimal"
        min={min}
        max={max}
        step={step}
        value={bozza ?? String(valore)}
        aria-label={etichetta}
        disabled={disabled}
        onChange={(e) => setBozza(e.target.value)}
        onBlur={conferma}
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.currentTarget.blur()
          // Esc rimette il valore salvato e resta nel campo: uscendo non c'è niente da salvare
          if (e.key === 'Escape') setBozza(null)
        }}
      />
      <span>{unita}</span>
    </label>
  )
}
