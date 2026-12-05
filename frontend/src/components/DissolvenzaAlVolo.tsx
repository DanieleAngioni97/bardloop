import { useEffect, useRef, useState } from 'react'
import type { StatoLento } from '../lib/player-store'
import { IconaNetto, IconaSalto } from './Icone'

type Modo = StatoLento['dissolvenza']

const MODI: { valore: Modo; nome: string; aiuto: string }[] = [
  { valore: 'brano', nome: 'Come le schede', aiuto: 'Ogni brano usa la scelta della sua scheda' },
  { valore: 'netto', nome: 'Netto', aiuto: 'Cambi di sezione e passaggi tra brani secchi, sulla battuta' },
  { valore: 'dissolvenza', nome: 'Dissolvenza', aiuto: 'Cambi di sezione e passaggi tra brani sfumati' },
]

const Simbolo = ({ modo }: { modo: Modo }) => (modo === 'netto' ? <IconaNetto /> : <IconaSalto />)

type Props = {
  stato: StatoLento
  azione: (nome: string, corpo?: unknown) => void
}

/** Scelta al volo, sopra le schede: si accende per un cambio e si rimette su «Come le schede». */
export function DissolvenzaAlVolo({ stato, azione }: Props) {
  const [aperta, setAperta] = useState(false)
  const radice = useRef<HTMLDivElement>(null)
  const modo = stato.dissolvenza
  const forzata = modo !== 'brano'

  useEffect(() => {
    if (!aperta) return
    const fuori = (e: PointerEvent) => {
      if (!radice.current?.contains(e.target as Node)) setAperta(false)
    }
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setAperta(false)
    }
    document.addEventListener('pointerdown', fuori)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', fuori)
      document.removeEventListener('keydown', esc)
    }
  }, [aperta])

  return (
    <div className="dissolvenza-al-volo" ref={radice}>
      <button
        className={`icona ${forzata ? 'forzata' : ''}`}
        aria-label="cambi netti o sfumati"
        aria-haspopup="menu"
        aria-expanded={aperta}
        title={forzata ? `Tutti i cambi: ${modo} (al posto delle schede)` : 'Cambi come le schede dei brani'}
        onClick={() => setAperta(!aperta)}
      >
        <Simbolo modo={modo} />
      </button>
      {aperta && (
        <div className="menu sopra" role="menu" aria-label="Cambi netti o sfumati">
          {MODI.map((m) => (
            <button
              key={m.valore}
              role="menuitemradio"
              aria-checked={modo === m.valore}
              title={m.aiuto}
              onClick={() => {
                azione('dissolvenza', { modalita: m.valore })
                setAperta(false)
              }}
            >
              {m.valore === 'brano' ? <span className="senza-simbolo" /> : <Simbolo modo={m.valore} />}
              {m.nome}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
