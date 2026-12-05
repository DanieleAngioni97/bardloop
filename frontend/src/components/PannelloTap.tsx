import { useCallback, useImperativeHandle, useState, type Ref } from 'react'
import { aggiungiTocco, misuraTap, PAUSA_AZZERA_MS, TOCCHI_MINIMI } from '../lib/tapTempo'

const scrivi = (bpm: number) => String(bpm).replace('.', ',')
const tocchiIn = (n: number) => `${n} ${n === 1 ? 'tocco' : 'tocchi'}`

type VistaProps = {
  /** Il tasto che fa lo stesso del pulsante, come si legge sul sistema in uso */
  tasto: string
  tocchi: number
  bpm: number | null
  onTap: () => void
  onUsa: (bpm: number) => void
}

/** Il pulsante Tap, cosa si è misurato e «Usa» per metterlo nel marcatore. */
export function VistaTap({ tasto, tocchi, bpm, onTap, onUsa }: VistaProps) {
  const stato =
    bpm !== null
      ? `${scrivi(bpm)} BPM, ${tocchiIn(tocchi)}`
      : tocchi === 0
        ? 'Batti a tempo con la musica'
        : `${tocchiIn(tocchi)}, ne servono ${TOCCHI_MINIMI}`
  return (
    <>
      <button
        onClick={onTap}
        title={`Batti a tempo con la musica: dal quarto tocco dà il BPM; dopo ${PAUSA_AZZERA_MS / 1000} secondi senza tocchi ricomincia (tasto ${tasto})`}
      >
        Tap
      </button>
      <span className="misura-tap" role="status">
        {stato}
      </span>
      <button
        disabled={bpm === null}
        onClick={() => bpm !== null && onUsa(bpm)}
        title={bpm === null ? 'Serve un BPM misurato: batti il Tap' : `Mette ${scrivi(bpm)} BPM nel marcatore scelto (si può annullare)`}
      >
        Usa
      </button>
    </>
  )
}

type Props = {
  tasto: string
  /** Mette il BPM misurato nel marcatore scelto */
  onUsa: (bpm: number) => void
  /** Dove il pannello mette la funzione del tocco, per il tasto della tastiera */
  tappa: Ref<() => void>
}

/** Il tap tempo: i tocchi si accumulano qui, il tasto della tastiera chiama `tappa`. */
export function PannelloTap({ tasto, onUsa, tappa }: Props) {
  const [tocchi, setTocchi] = useState<number[]>([])
  const tocca = useCallback(() => {
    const ora = performance.now()
    setTocchi((t) => aggiungiTocco(t, ora))
  }, [])
  useImperativeHandle(tappa, () => tocca, [tocca])
  const misura = misuraTap(tocchi)
  return <VistaTap tasto={tasto} tocchi={misura.tocchi} bpm={misura.bpm} onTap={tocca} onUsa={onUsa} />
}
