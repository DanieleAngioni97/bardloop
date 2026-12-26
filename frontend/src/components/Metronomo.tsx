import { useRef, useState } from 'react'
import type { Clic } from '../api'
import { useChiudiFuori } from '../useChiudiFuori'
import { IconaApri, IconaMetronomo } from './Icone'

const SUONI: { valore: Clic['suono']; nome: string }[] = [
  { valore: 'legno', nome: 'Legno' },
  { valore: 'bip', nome: 'Bip' },
  { valore: 'hihat', nome: 'Hi-hat' },
]

type Props = {
  clic: Clic
  onCambia: (corpo: Partial<Clic>) => void
}

/** Il clic sui battiti, per controllare la griglia: un clic accende, la punta apre volume e suono. */
export function Metronomo({ clic, onCambia }: Props) {
  const [aperto, setAperto] = useState(false)
  const radice = useRef<HTMLDivElement>(null)

  useChiudiFuori(aperto, () => setAperto(false), (el) => radice.current?.contains(el) ?? false)

  return (
    <div className="metronomo" ref={radice}>
      <button
        className="icona"
        aria-pressed={clic.acceso}
        aria-label="clic sui battiti"
        title="Clic sui battiti: l'uno è più acuto (tasto destro per volume e suono)"
        onClick={() => onCambia({ acceso: !clic.acceso })}
        onContextMenu={(e) => {
          e.preventDefault()
          setAperto(true)
        }}
      >
        <IconaMetronomo />
      </button>
      <button
        className="icona apri"
        aria-label="volume e suono del clic"
        aria-expanded={aperto}
        aria-haspopup="dialog"
        title="Volume e suono del clic"
        onClick={() => setAperto(!aperto)}
      >
        <IconaApri size={14} />
      </button>
      {aperto && (
        <div className="pannello-clic" role="dialog" aria-label="Volume e suono del clic">
          <label className="riga-pannello">
            <span>Volume</span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={clic.volume}
              aria-label="volume del clic"
              onChange={(e) => onCambia({ volume: Number(e.target.value) })}
            />
          </label>
          <div className="suoni-clic" role="radiogroup" aria-label="suono del clic">
            {SUONI.map((s) => (
              <button
                key={s.valore}
                role="radio"
                aria-checked={clic.suono === s.valore}
                onClick={() => onCambia({ suono: s.valore, acceso: true })}
              >
                {s.nome}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
