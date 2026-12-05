import { useState } from 'react'
import type { Soundboard } from '../../lib/soundboard'
import { CampoSalvato } from './CampiTesto'

type Props = {
  tavola: Soundboard
  /** Le ambientazioni già usate, da suggerire */
  ambientazioni: string[]
  salvato: boolean
  onCambia: (tavola: Soundboard, etichetta: string) => void
  onRiordinaTasti: () => void
  onElimina: () => void
}

/** L'Ispettore quando nessun suono è scelto: le impostazioni della soundboard. In Modifica c'è sempre. */
export function IspettoreSoundboard({ tavola, ambientazioni, salvato, onCambia, onRiordinaTasti, onElimina }: Props) {
  // la soundboard cancellata non torna con Annulla (il file sparisce): qui sì, una conferma, ma sul posto
  const [conferma, setConferma] = useState(false)
  return (
    <aside className="ispettore con-corpo di-board" aria-label="Impostazioni della soundboard">
      <div className="isp-testa">
        <div className="isp-titolo">
          <h3>Soundboard</h3>
          <div className={`stato ${salvato ? 'salvato' : ''}`}>{salvato ? 'Salvato' : 'Nessun suono selezionato'}</div>
        </div>
      </div>
      <div className="isp-corpo">
        <p className="aiuto">Clic su un riquadro per modificarlo, doppio clic per rinominarlo.</p>
        <CampoSalvato etichetta="Nome" valore={tavola.nome} onSalva={(nome) => onCambia({ ...tavola, nome }, 'Rinominata la soundboard')} />
        <CampoSalvato
          etichetta="Ambientazione"
          valore={tavola.ambientazione ?? ''}
          placeholder="Fantasy, Horror, Fantascienza…"
          lista="ambientazioni"
          obbligatorio={false}
          onSalva={(a) => onCambia({ ...tavola, ambientazione: a || null }, "Cambiata l'ambientazione")}
        />
        <datalist id="ambientazioni">
          {ambientazioni.map((a) => (
            <option key={a} value={a} />
          ))}
        </datalist>
        <div className="ispettore-campo">
          Tasti
          <button className="largo" onClick={onRiordinaTasti}>
            Riordina i tasti come la griglia
          </button>
          <p className="aiuto">Ogni suono tiene il suo tasto quando lo sposti. Questo li rimette in fila, da 1 in poi.</p>
        </div>
      </div>
      <div className="isp-azioni">
        {conferma ? (
          <>
            <button onClick={() => setConferma(false)}>Tieni la soundboard</button>
            <button className="pericolo" onClick={onElimina}>
              Elimina davvero
            </button>
          </>
        ) : (
          <button className="pericolo" onClick={() => setConferma(true)}>
            Elimina la soundboard
          </button>
        )}
      </div>
    </aside>
  )
}
