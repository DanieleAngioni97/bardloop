import { useEffect, useRef, useState } from 'react'
import type { Brano, Playlist } from '../../api'
import { useComandi } from '../../comandi'
import { useLibreria } from '../../libreria-contesto'
import { statoBox } from '../../lib/anteprima'
import { ordineIndici, prossimoOrdinamento, type Colonna } from '../../lib/ordina-brani'
import { indiceFinale, indiciReali, playlistSpostata } from '../../lib/riordina-playlist'
import { formatMinutiSecondi } from '../../lib/tempo'
import type { Apertura } from '../MenuAzioni'
import { Copertina } from './Copertina'
import { MenuBrano } from './MenuBrano'
import { useOrdinamento } from './useOrdinamento'
import { useRiordinoRighe } from './useRiordinoRighe'

type Props = {
  brani: Brano[]
  /** Copertina piccola e colonna Album: servono fuori dalla pagina di un album. */
  conAlbum?: boolean
  /** La playlist che l'elenco mostra, intera (anche i brani che la libreria non ha più): le righe si riordinano a mano. */
  playlist?: Playlist
  /** Come si chiama questa vista (`brani`, `album:<id>`, `playlist:<id>`…): l'ordinamento scelto si ricorda per vista. */
  vista?: string
}

/** Righe di brani come nelle app di streaming: doppio clic suona da lì in poi. */
export function ElencoBrani({ brani: naturali, conAlbum = false, playlist, vista }: Props) {
  const { azione, vai, avviso, branoCorrente, suona } = useComandi()
  const { alternaPreferito, salvaPlaylist, playlist: playlistDellaLibreria } = useLibreria()
  const { ordinamento, imposta } = useOrdinamento(vista)
  // le righe seguono l'ordinamento scelto; il doppio clic suona in quest'ordine, come nelle app di streaming
  const posizioni = ordineIndici(naturali, ordinamento)
  const brani = posizioni.map((i) => naturali[i])
  const ids = brani.map((b) => b.id)
  const suonaDa = (indice: number) => azione('suona-coda', { ids, indice })
  // una sola tendina aperta alla volta: quella della riga indicata
  const [menu, setMenu] = useState<{ indice: number; apertura: Apertura } | null>(null)

  // Riordino: la coda che suona è una copia fatta al doppio clic e non cambia; la playlist nuova vale dal prossimo avvio.
  // Con un ordinamento attivo le righe non sono nell'ordine della playlist: il riordino si spegne, come su Spotify.
  const ordinabile = playlist !== undefined && brani.length > 1 && !ordinamento
  const radice = useRef<HTMLDivElement>(null)
  // posizioni nella playlist intera: le righe sono solo i brani che la libreria ha ancora
  const realiNaturali = playlist ? indiciReali(playlist.brani, naturali.map((b) => b.id)) : []
  const reali = posizioni.map((i) => realiNaturali[i])
  // dal menu: chi ha usato la tastiera ritrova il fuoco sul brano spostato, che nel frattempo ha cambiato riga
  const focoSu = useRef<number | null>(null)
  const riordina = async (da: number, a: number) => {
    const nuova = playlist && playlistSpostata(playlist, ids, da, a)
    if (!nuova) return
    try {
      await salvaPlaylist(nuova)
    } catch (e) {
      focoSu.current = null
      avviso((e as Error).message)
    }
  }
  // Lasciare una riga su una playlist della barra la aggiunge in fondo (anche i doppioni: la playlist li ammette).
  const suPlaylist = async (da: number, id: string) => {
    const bersaglio = playlistDellaLibreria.find((p) => p.id === id)
    if (!bersaglio || !brani[da]) return
    try {
      await salvaPlaylist({ ...bersaglio, brani: [...bersaglio.brani, brani[da].id] })
      avviso(`Aggiunto a ${bersaglio.nome}`)
    } catch (e) {
      avviso((e as Error).message)
    }
  }
  const { trascinamento, fantasma, alPuntatoreGiu } = useRiordinoRighe(radice, {
    riordina: ordinabile,
    onSposta: riordina,
    onSuPlaylist: suPlaylist,
    escludi: playlist?.id,
  })
  const ordineIds = ids.join('\u0000')
  useEffect(() => {
    const indice = focoSu.current
    focoSu.current = null
    if (indice === null) return
    radice.current?.querySelectorAll('.riga:not(.testa)')[indice]?.querySelector<HTMLElement>('.menu-azioni > .icona')?.focus()
  }, [ordineIds])
  const spostaDalMenu = (da: number, verso: -1 | 1) => {
    const a = da + verso
    focoSu.current = a
    avviso(`«${brani[da].titolo}» è ora al posto ${a + 1} di ${brani.length}`)
    riordina(da, a)
  }

  const intestazione = (colonna: Colonna, testo: string, classe = '') => {
    const attiva = ordinamento?.colonna === colonna
    const verso = !attiva ? 'none' : ordinamento.direzione === 'asc' ? 'ascending' : 'descending'
    return (
      <span role="columnheader" className={classe} aria-sort={verso}>
        <button
          className={`ordina ${attiva ? 'attiva' : ''}`}
          data-colonna={colonna}
          onClick={() => imposta(prossimoOrdinamento(ordinamento, colonna))}
        >
          {testo}
          {attiva && (
            <span className="freccia" aria-hidden="true">
              {ordinamento.direzione === 'asc' ? '↑' : '↓'}
            </span>
          )}
        </button>
      </span>
    )
  }

  return (
    <>
      {playlist && ordinamento && naturali.length > 1 && (
        <p className="nota-ordine" role="note">
          Con un ordinamento attivo i brani non si trascinano per riordinarli.
          <button className="link" onClick={() => imposta(null)}>
            Torna all'ordine della playlist
          </button>
        </p>
      )}
      <div
        ref={radice}
        className={`elenco-brani ${conAlbum ? 'con-album' : ''} ${ordinabile ? 'ordinabile' : ''}`}
        role="table"
        aria-label="Brani"
      >
        <div className="riga testa" role="row">
          <span role="columnheader" className="num">
            #
          </span>
          <span role="presentation" className="testa-titolo">
            {intestazione('titolo', 'Titolo')}
            {intestazione('artista', 'Artista')}
          </span>
          {conAlbum && intestazione('album', 'Album')}
          <span role="columnheader" className="num" aria-label="Preferito" />
          {intestazione('durata', 'Durata', 'num')}
          <span role="columnheader" aria-label="Azioni" />
        </div>
        {brani.map((b, i) => {
          const corrente = b.id === branoCorrente
          const conSezioni = b.sezioni.length > 0
          // la riga presa si attenua; una linea segna dove cadrebbe (sotto l'ultima se il posto è in fondo)
          const segno =
            trascinamento === null ||
            trascinamento.bersaglio !== null ||
            indiceFinale(trascinamento.da, trascinamento.posto) === trascinamento.da
              ? ''
              : trascinamento.posto === i
                ? 'rilascio-sopra'
                : trascinamento.posto === brani.length && i === brani.length - 1
                  ? 'rilascio-sotto'
                  : ''
          return (
            <div
              key={`${b.id}-${i}`}
              role="row"
              className={`riga ${corrente ? 'corrente' : ''} ${conSezioni ? 'con-sezioni' : ''} ${trascinamento?.da === i ? 'trascinata' : ''} ${segno}`}
              onPointerDown={(e) => alPuntatoreGiu(e, i)}
              onDoubleClick={() => suonaDa(i)}
              onContextMenu={(e) => {
                e.preventDefault()
                setMenu({ indice: i, apertura: { x: e.clientX, y: e.clientY } })
              }}
            >
              <span role="cell" className="num posizione">
                {ordinabile && <span className="maniglia" aria-hidden="true" />}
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
                  daPlaylist={playlist ? { playlist, posizione: reali[i] ?? i } : undefined}
                  riordino={
                    ordinabile
                      ? { su: i > 0, giu: i < brani.length - 1, sposta: (verso) => spostaDalMenu(i, verso) }
                      : undefined
                  }
                  apertura={menu?.indice === i ? menu.apertura : null}
                  onApertura={(apertura) => setMenu(apertura ? { indice: i, apertura } : null)}
                />
              </span>
            </div>
          )
        })}
        {trascinamento && (
          <div
            ref={fantasma}
            className="fantasma-riga"
            aria-hidden="true"
            style={{ transform: `translate(${trascinamento.x + 14}px, ${trascinamento.y + 10}px)` }}
          >
            {brani[trascinamento.da]?.titolo}
          </div>
        )}
      </div>
    </>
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
