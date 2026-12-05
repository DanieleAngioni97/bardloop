import { useState } from 'react'
import type { RisultatoFreesound } from '../../api'
import {
  formatData,
  formatDurataSuono,
  formatFile,
  formatVoto,
  riassunto,
  testoAvanzamento,
  testoDescrizione,
  type Avanzamento,
} from '../../lib/freesound'
import { NOME_TIPO, type TipoSuono } from '../../lib/soundboard'

type Props = {
  r: RisultatoFreesound
  /** il gruppo dove arriva il suono */
  gruppo: string
  previsto: { tipo: TipoSuono; nota: string }
  ascolta: boolean
  stato: 'libero' | 'aggiunto' | 'scarica'
  avanzamento: Avanzamento | 'attesa' | null
  /** perché l'ultimo scaricamento non è riuscito */
  errore: string | null
  /** senza accesso a Freesound si cerca e si ascolta, ma non si scarica */
  puoAggiungere: boolean
  /** un altro suono si sta scaricando: Freesound limita le richieste, si va uno alla volta */
  occupato: boolean
  onAscolta: () => void
  onAggiungi: () => void
  onSimili: () => void
}

const Icona = ({ ferma }: { ferma: boolean }) => (
  <svg viewBox="0 0 12 12" aria-hidden="true">
    {ferma ? <path d="M2.5 1h2.5v10H2.5zM7 1h2.5v10H7z" /> : <path d="M2.5 1v10l8-5z" />}
  </svg>
)

/**
 * La scheda di un suono di Freesound, a destra dei risultati: «Aggiungi» in testa (in fondo lo
 * copriva l'avviso), poi forma d'onda e spettrogramma, i dati, i tag e la descrizione.
 */
export function SchedaSuono({
  r,
  gruppo,
  previsto,
  ascolta,
  stato,
  avanzamento,
  errore,
  puoAggiungere,
  occupato,
  onAscolta,
  onAggiungi,
  onSimili,
}: Props) {
  const [aperta, setAperta] = useState(false)
  const caricato = formatData(r.creato)
  const voto = formatVoto(r)
  const file = formatFile(r)
  const descrizione = riassunto(testoDescrizione(r.descrizione), aperta)
  const onda = r.forma_onda_l ?? r.forma_onda

  return (
    <article className="scheda-suono" aria-label={`Scheda di ${r.nome}`}>
      <div className="scheda-testa">
        <div className="scheda-titolo">
          <h3>{r.nome}</h3>
          <p className="autore">
            di{' '}
            <a href={r.pagina} target="_blank" rel="noopener noreferrer" title="Apri la pagina del suono su Freesound">
              {r.autore}
            </a>
            {caricato && `, caricato il ${caricato}`}
          </p>
        </div>
        {stato === 'aggiunto' ? (
          <button className="scheda-aggiungi" disabled>{`Aggiunto in «${gruppo}»`}</button>
        ) : (
          <button
            className="primario scheda-aggiungi"
            disabled={stato === 'scarica' || occupato || !puoAggiungere}
            title={puoAggiungere ? undefined : "Per aggiungere serve l'accesso a Freesound, in Impostazioni"}
            onClick={onAggiungi}
          >
            {stato === 'scarica' ? 'Scarico…' : `Aggiungi in «${gruppo}»`}
          </button>
        )}
      </div>
      {stato === 'scarica' && <StatoScarico avanzamento={avanzamento} />}
      {errore && stato === 'libero' && (
        <p className="scheda-errore" role="alert">
          Non scaricato: {errore}
        </p>
      )}

      <div className="onda-grande">
        <button
          className="play"
          onClick={onAscolta}
          aria-label={ascolta ? 'Ferma anteprima' : 'Ascolta anteprima'}
          aria-pressed={ascolta}
        >
          <Icona ferma={ascolta} />
        </button>
        {onda ? (
          <img className="onda-immagine" src={onda} alt="" />
        ) : (
          <p className="senza-immagine">Freesound non ha ancora calcolato la forma d'onda</p>
        )}
        {r.spettrogramma_l && <img className="spettro" src={r.spettrogramma_l} alt="" title="Spettrogramma" />}
        <div className="tempi">
          <span>0:00</span>
          <span>{formatDurataSuono(r.durata_s)}</span>
        </div>
      </div>

      <dl className="dati">
        <div>
          <dt>Durata</dt>
          <dd>{formatDurataSuono(r.durata_s)}</dd>
        </div>
        <div>
          <dt>Diventa</dt>
          <dd>
            {NOME_TIPO[previsto.tipo]} <span className="nota">{`(${previsto.nota})`}</span>
          </dd>
        </div>
        {r.licenza && (
          <div>
            <dt>Licenza</dt>
            <dd className="licenza" title={r.licenza === 'CC0' ? "La licenza CC0 non chiede di citare l'autore" : undefined}>
              <b>{r.licenza}</b>
              {r.licenza === 'CC0' && 'uso libero, senza citare'}
            </dd>
          </div>
        )}
        {voto && (
          <div>
            <dt>Voti</dt>
            <dd>
              {voto.voto} {voto.voti && <span className="nota">{`(${voto.voti})`}</span>}
            </dd>
          </div>
        )}
        {r.download !== null && (
          <div>
            <dt>Download</dt>
            <dd>{r.download.toLocaleString('it-IT')}</dd>
          </div>
        )}
        {file && (
          <div>
            <dt>File</dt>
            <dd>{file}</dd>
          </div>
        )}
      </dl>

      {r.tag.length > 0 && (
        <div className="etichette">
          {r.tag.map((t) => (
            <span key={t}>{t}</span>
          ))}
        </div>
      )}

      {descrizione.testo && (
        <p className="descrizione">
          {descrizione.testo}
          {descrizione.tagliato && (
            <>
              {' '}
              <button className="link" aria-expanded={aperta} onClick={() => setAperta(!aperta)}>
                {aperta ? 'meno' : 'altro'}
              </button>
            </>
          )}
        </p>
      )}

      <div className="scheda-piede">
        <button onClick={onSimili}>Cerca suoni simili</button>
      </div>
    </article>
  )
}

/** Sotto «Aggiungi», mentre il server scarica l'originale: quanto è arrivato. */
function StatoScarico({ avanzamento }: { avanzamento: Avanzamento | 'attesa' | null }) {
  if (avanzamento === null || avanzamento === 'attesa') {
    return (
      <p className="scheda-scarico">
        <progress aria-label="Scaricamento" />
        Chiedo l'originale a Freesound…
      </p>
    )
  }
  return (
    <p className="scheda-scarico">
      <progress
        aria-label="Scaricamento"
        value={avanzamento.attesi_b ? avanzamento.arrivati_b : undefined}
        max={avanzamento.attesi_b ?? undefined}
      />
      {testoAvanzamento(avanzamento)}
    </p>
  )
}
