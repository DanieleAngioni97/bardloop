import { useState } from 'react'
import type { Brano, Playlist } from '../../api'
import { useComandi } from '../../comandi'
import { useLibreria } from '../../libreria-contesto'
import { statoBox } from '../../lib/anteprima'
import { formatMinutiSecondi } from '../../lib/tempo'
import type { Apertura } from '../MenuAzioni'
import { Copertina } from './Copertina'
import { MenuBrano } from './MenuBrano'

type Props = {
  brani: Brano[]
  /** Copertina piccola e colonna Album: servono fuori dalla pagina di un album. */
  conAlbum?: boolean
  playlist?: Playlist
}

/** Righe di brani come nelle app di streaming: doppio clic suona da lì in poi. */
export function ElencoBrani({ brani, conAlbum = false, playlist }: Props) {
  const { azione, vai, branoCorrente, suona } = useComandi()
  const { alternaPreferito } = useLibreria()
  const ids = brani.map((b) => b.id)
  const suonaDa = (indice: number) => azione('suona-coda', { ids, indice })
  // una sola tendina aperta alla volta: quella della riga indicata
  const [menu, setMenu] = useState<{ indice: number; apertura: Apertura } | null>(null)

  return (
    <div className={`elenco-brani ${conAlbum ? 'con-album' : ''}`} role="table" aria-label="Brani">
      <div className="riga testa" role="row">
        <span role="columnheader" className="num">
          #
        </span>
        <span role="columnheader">Titolo</span>
        {conAlbum && <span role="columnheader">Album</span>}
        <span role="columnheader" className="num" aria-label="Preferito" />
        <span role="columnheader" className="num">
          Durata
        </span>
        <span role="columnheader" aria-label="Azioni" />
      </div>
      {brani.map((b, i) => {
        const corrente = b.id === branoCorrente
        const conSezioni = b.sezioni.length > 0
        return (
          <div
            key={`${b.id}-${i}`}
            role="row"
            className={`riga ${corrente ? 'corrente' : ''} ${conSezioni ? 'con-sezioni' : ''}`}
            onDoubleClick={() => suonaDa(i)}
            onContextMenu={(e) => {
              e.preventDefault()
              setMenu({ indice: i, apertura: { x: e.clientX, y: e.clientY } })
            }}
          >
            <span role="cell" className="num posizione">
              <span className="numero">
                {corrente && suona ? <span className="equalizzatore" aria-label="In riproduzione" /> : i + 1}
              </span>
              <button className="icona suona-riga" aria-label={`Suona ${b.titolo}`} onClick={() => suonaDa(i)}>
                ▶
              </button>
            </span>
            <span role="cell" className="titolo-cella">
              {conAlbum && <Copertina id={b.id} titolo={b.album || b.titolo} className="mini" />}
              <span className="titolo-testo">
                <span className="titolo">
                  <span className="titolo-nome">{b.titolo}</span>
                </span>
                {b.artista && (
                  <button className="link artista" onClick={() => vai({ tipo: 'artista', nome: b.artista })}>
                    {b.artista}
                  </button>
                )}
              </span>
              {conSezioni && <AnteprimaSezioni brano={b} />}
            </span>
            {conAlbum && (
              <span role="cell">
                {b.album_id && (
                  <button
                    className="link artista"
                    onClick={() => vai({ tipo: 'album-dettaglio', id: b.album_id })}
                  >
                    {b.album}
                  </button>
                )}
              </span>
            )}
            <span role="cell" className="num">
              <button
                className={`icona cuore ${b.preferito ? 'attivo' : ''}`}
                aria-pressed={b.preferito}
                aria-label={b.preferito ? `Togli ${b.titolo} dai preferiti` : `Aggiungi ${b.titolo} ai preferiti`}
                onClick={() => alternaPreferito(b.id)}
              >
                {b.preferito ? '♥' : '♡'}
              </button>
            </span>
            <span role="cell" className="num tempo">
              {formatMinutiSecondi(b.durata_s)}
            </span>
            <span role="cell">
              <MenuBrano
                brano={b}
                daPlaylist={playlist ? { playlist, posizione: i } : undefined}
                apertura={menu?.indice === i ? menu.apertura : null}
                onApertura={(apertura) => setMenu(apertura ? { indice: i, apertura } : null)}
              />
            </span>
          </div>
        )
      })}
    </div>
  )
}

/** Cosa offre il brano in adaptive: un box per sezione, tutti larghi uguali, nell'ordine della scheda,
 *  su una riga propria sotto titolo e artista che va a capo: restano tutti nella colonna Titolo.
 *  Un clic passa a quella sezione: alla battuta, con dissolvenza dal brano che suona. */
function AnteprimaSezioni({ brano }: { brano: Brano }) {
  const { azione, ascolto } = useComandi()
  return (
    <span className="anteprima-sezioni" role="group" aria-label={`Sezioni di ${brano.titolo}`}>
      {brano.sezioni.map((nome, indice) => (
        <button
          key={nome}
          className={`box ${statoBox(ascolto, brano.id, indice) ?? ''}`}
          title={nome}
          aria-label={`Passa a ${nome} di ${brano.titolo}`}
          onClick={() => azione('sezione-brano', { id: brano.id, indice })}
          onDoubleClick={(e) => e.stopPropagation()}
        >
          {nome}
        </button>
      ))}
    </span>
  )
}
