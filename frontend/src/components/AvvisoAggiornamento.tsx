import { useEffect, useState, useSyncExternalStore, type KeyboardEvent } from 'react'
import { api } from '../api'
import { creaControllo, percentuale, pesoScaricato, testoFase, type Vista } from '../lib/aggiornamento'

export type AzioniAvviso = {
  aggiorna: () => void | Promise<void>
  salvaEAggiorna: () => void | Promise<void>
  annulla: () => void
  piuTardi: () => void
  chiudi: () => void
}

const titolo = (versione: string) => `Bardloop ${versione} è disponibile`

function LinkPagina({ url, testo }: { url: string | null; testo: string }) {
  if (!url) return null
  return (
    <a href={url} target="_blank" rel="noopener noreferrer">
      {testo}
    </a>
  )
}

// `autoFocus` di React vale solo per pulsanti e campi: la finestra prende il focus all'apertura da qui
const focalizza = (el: HTMLElement | null) => el?.focus()

// nella finestra di installazione non c'è niente da raggiungere con Tab: il focus resta lì
const bloccaTab = (e: KeyboardEvent) => {
  if (e.key === 'Tab') e.preventDefault()
}

function Installazione({ vista }: { vista: Extract<Vista, { tipo: 'installa' | 'riavvio' }> }) {
  const stato = vista.tipo === 'installa' ? vista.stato : null
  const valore = stato ? percentuale(stato) : null
  return (
    <div className="agg-velo">
      {/* il focus entra nella finestra, che altrimenti lascerebbe la tastiera sull'app dietro */}
      <div
        className="agg-dialogo"
        role="dialog"
        aria-modal="true"
        aria-labelledby="agg-titolo"
        aria-describedby="agg-fase"
        tabIndex={-1}
        ref={focalizza}
        onKeyDown={bloccaTab}
      >
        <h2 id="agg-titolo">{stato ? `Aggiorno Bardloop alla ${vista.versione}` : 'Bardloop si riavvia…'}</h2>
        <p id="agg-fase" role="status" aria-live="polite">
          {stato ? testoFase(stato) : "L'aggiornamento è installato: l'app si riapre da sola."}
        </p>
        <div
          className={valore === null ? 'agg-barra senza-misura' : 'agg-barra'}
          role="progressbar"
          aria-label="Avanzamento dell'aggiornamento"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={valore ?? undefined}
        >
          <span style={valore === null ? undefined : { width: `${valore}%` }} />
        </div>
        <p className="agg-peso">{(stato && pesoScaricato(stato)) || ' '}</p>
        <p className="agg-nota">Non chiudere Bardloop: quando ha finito, si riapre da sola.</p>
      </div>
    </div>
  )
}

/** Le viste dell'avviso, pure: tutto ciò che cambia sta nella `vista` e nelle `azioni`. */
export function VistaAvviso({ vista, azioni }: { vista: Vista; azioni: AzioniAvviso }) {
  switch (vista.tipo) {
    case 'nessuna':
      return null
    case 'disponibile':
      return (
        <div className="aggiornamento" role="status">
          <p className="agg-testo">{titolo(vista.versione)}</p>
          <div className="agg-azioni">
            <button type="button" className="primario" onClick={() => void azioni.aggiorna()}>
              Aggiorna
            </button>
            <button type="button" onClick={azioni.piuTardi}>
              Più tardi
            </button>
          </div>
        </div>
      )
    case 'manuale':
      return (
        <div className="aggiornamento" role="status">
          <div className="agg-testo">
            <p>{titolo(vista.versione)}</p>
            <p className="agg-dettaglio">
              {vista.motivo} <LinkPagina url={vista.url} testo="Apri la pagina della versione" />
            </p>
          </div>
          <div className="agg-azioni">
            <button type="button" onClick={azioni.piuTardi}>
              Più tardi
            </button>
          </div>
        </div>
      )
    case 'fallito':
      return (
        <div className="aggiornamento fallito" role="alert">
          <div className="agg-testo">
            <p>{vista.messaggio}</p>
            {vista.url && (
              <p className="agg-dettaglio">
                <LinkPagina url={vista.url} testo="Apri la pagina della release" />
              </p>
            )}
          </div>
          <div className="agg-azioni">
            <button type="button" autoFocus onClick={azioni.chiudi}>
              Chiudi
            </button>
          </div>
        </div>
      )
    case 'conferma':
      return (
        <div className="aggiornamento" role="group" aria-label="Aggiornamento di Bardloop">
          <div className="agg-testo">
            <p>La scheda ha modifiche non salvate</p>
            <p className="agg-dettaglio">Per aggiornarsi Bardloop si riavvia: salva la scheda prima, così non le perdi.</p>
            {vista.messaggio && (
              <p className="agg-dettaglio agg-errore" role="alert">
                {vista.messaggio}
              </p>
            )}
          </div>
          <div className="agg-azioni">
            <button type="button" className="primario" autoFocus onClick={() => void azioni.salvaEAggiorna()}>
              Salva e aggiorna
            </button>
            <button type="button" onClick={azioni.annulla}>
              Annulla
            </button>
          </div>
        </div>
      )
    case 'installa':
    case 'riavvio':
      return <Installazione vista={vista} />
    case 'errore':
      return (
        <div className="aggiornamento fallito" role="alert">
          <div className="agg-testo">
            <p>L'aggiornamento non è riuscito</p>
            <p className="agg-dettaglio">
              {vista.messaggio} <LinkPagina url={vista.url} testo="Scarica la versione dalla sua pagina" />
            </p>
          </div>
          <div className="agg-azioni">
            <button type="button" autoFocus onClick={azioni.chiudi}>
              Chiudi
            </button>
          </div>
        </div>
      )
  }
}

type AvvisoProps = {
  /** La scheda aperta ha modifiche non salvate. */
  sporco: boolean
  /** Salva la scheda aperta; falso se non ci riesce. */
  salva: () => Promise<boolean>
}

/** Avviso di una versione nuova di Bardloop: propone l'aggiornamento e ne segue l'installazione. */
export function AvvisoAggiornamento({ sporco, salva }: AvvisoProps) {
  const [controllo] = useState(() =>
    creaControllo({
      leggi: api.aggiornamento,
      installa: api.installaAggiornamento,
      stato: api.statoAggiornamento,
    }),
  )
  useEffect(() => controllo.avvia(), [controllo])
  const vista = useSyncExternalStore(controllo.iscriviti, controllo.vista)

  return (
    <VistaAvviso
      vista={vista}
      azioni={{
        aggiorna: () => controllo.aggiorna(sporco),
        salvaEAggiorna: () => controllo.salvaEAggiorna(salva),
        annulla: controllo.annulla,
        piuTardi: controllo.piuTardi,
        chiudi: controllo.chiudi,
      }}
    />
  )
}
