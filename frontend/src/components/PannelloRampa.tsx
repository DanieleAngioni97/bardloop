import { useState } from 'react'
import { bpmDopoTratto, conRampa, type Griglia } from '../lib/tempo'

export type VistaRampaProps = {
  bpmArrivo: string
  /** Perché la rampa non si può fare, se non si può */
  errore: string | null
  onBpmArrivo: (testo: string) => void
  onApplica: () => void
}

/** Il campo del BPM di arrivo, il pulsante Rampa e, se non si può fare, il perché. */
export function VistaRampa({ bpmArrivo, errore, onBpmArrivo, onApplica }: VistaRampaProps) {
  return (
    <>
      <label className="campo" title="Il BPM a cui arriva la rampa, e da cui ripartono le battute dopo il tratto">
        <input
          type="number"
          step="0.001"
          min="1"
          aria-label="BPM di arrivo"
          value={bpmArrivo}
          onChange={(e) => onBpmArrivo(e.target.value)}
        />
        <span>BPM di arrivo</span>
      </label>
      <button
        disabled={errore !== null}
        onClick={onApplica}
        title="Accelerando o rallentando: l'inizio e la fine del tratto sono due «uno», il BPM di partenza viene dalle battute in mezzo e dal BPM di arrivo"
      >
        Rampa
      </button>
      {errore !== null && (
        <span className="avviso-rampa" role="status">
          {errore}
        </span>
      )}
    </>
  )
}

type Props = {
  griglia: Griglia
  tratto: { da: number; a: number }
  /** Le battute in mezzo al tratto, dal campo «battute» */
  battute: number
  onApplica: (griglia: Griglia, etichetta: string) => void
}

const scrivi = (x: number) => String(Math.round(x * 1000) / 1000)

/** La rampa nel tratto selezionato: il BPM di arrivo parte da quello che c'è dopo il tratto. */
export function PannelloRampa({ griglia, tratto, battute, onApplica }: Props) {
  // quello che si sta scrivendo; null finché il campo mostra il BPM che c'è dopo il tratto
  const [scritto, setScritto] = useState<string | null>(null)
  const bpmArrivo = scritto ?? scrivi(bpmDopoTratto(griglia, tratto.da, battute))
  const esito = conRampa(griglia, tratto.da, tratto.a, battute, Number(bpmArrivo.replace(',', '.')))
  const errore = 'errore' in esito ? esito.errore : null
  return (
    <VistaRampa
      bpmArrivo={bpmArrivo}
      errore={errore}
      onBpmArrivo={setScritto}
      onApplica={() => {
        if ('griglia' in esito) onApplica(esito.griglia, `Rampa di ${battute} battute a ${bpmArrivo} BPM`)
      }}
    />
  )
}
