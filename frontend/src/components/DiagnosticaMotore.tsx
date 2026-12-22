import { useComandi } from '../comandi'
import { copiaTesto, riepilogoDiagnostica, testoDiagnostica, type Diagnostica } from '../lib/diagnostica'
import type { LetturaDiagnostica } from '../useDiagnostica'

type Props = {
  dati: Diagnostica | null
  errore: string | null
  inCorso: boolean
  onAggiorna: () => void
  onCopia: () => void
}

/** Il testo di cosa fa Pd, due pulsanti e niente altro: serve a chi aiuta, non a chi ascolta. */
export function VistaDiagnostica({ dati, errore, inCorso, onAggiorna, onCopia }: Props) {
  const riepilogo = dati ? riepilogoDiagnostica(dati) : null
  return (
    <div className="diagnostica">
      <p className="imp-nota">
        Cosa sta facendo il motore audio. Se qualcosa non suona bene, premi Copia e incollalo nel messaggio a chi ti
        aiuta.
      </p>
      <div className="diagnostica-azioni">
        <button onClick={onAggiorna} disabled={inCorso}>
          {inCorso ? 'Aggiorno…' : 'Aggiorna'}
        </button>
        <button onClick={onCopia} disabled={dati === null}>
          Copia
        </button>
      </div>
      {errore && (
        <p className="imp-nota diagnostica-errore" role="alert">
          {errore}
        </p>
      )}
      {riepilogo && (
        <ul className="diagnostica-frequenze" aria-label="Frequenze dell'audio">
          {riepilogo.frequenze.map((riga) => (
            <li key={riga}>{riga}</li>
          ))}
        </ul>
      )}
      {riepilogo && riepilogo.avvisi.length > 0 && (
        <div className="diagnostica-avvisi" role="status">
          {riepilogo.avvisi.map((avviso) => (
            <p key={avviso}>{avviso}</p>
          ))}
        </div>
      )}
      {dati ? (
        <pre className="diagnostica-testo" tabIndex={0} aria-label="Diagnostica del motore">
          {testoDiagnostica(dati)}
        </pre>
      ) : (
        inCorso && <p className="imp-nota">Leggo il motore…</p>
      )}
    </div>
  )
}

export function DiagnosticaMotore({ lettura }: { lettura: LetturaDiagnostica }) {
  const { avviso } = useComandi()
  const { dati, errore, inCorso, aggiorna } = lettura

  const copia = async () => {
    if (!dati) return
    const fatto = await copiaTesto(testoDiagnostica(dati), navigator.clipboard)
    avviso(fatto ? 'Diagnostica copiata' : 'Copia non riuscita: seleziona il testo e copialo a mano')
  }

  return (
    <VistaDiagnostica dati={dati} errore={errore} inCorso={inCorso} onAggiorna={() => void aggiorna()} onCopia={copia} />
  )
}
