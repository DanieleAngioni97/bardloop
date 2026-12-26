import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { Brano, Playlist } from '../../api'
import { useComandi } from '../../comandi'
import { useLibreria } from '../../libreria-contesto'
import { statoBox } from '../../lib/anteprima'
import { quandoDalClic } from '../../lib/attesa'
import { registraChiusuraEsc } from '../../lib/chiusuraEsc'
import { ordineIndici, prossimoOrdinamento, type Colonna } from '../../lib/ordina-brani'
import {
  gruppoCambia,
  indiceFinale,
  indiciReali,
  playlistGruppoSpostata,
  playlistSpostata,
  spostaGruppo,
} from '../../lib/riordina-playlist'
import { dopoClic, NESSUNA, type Selezione } from '../../lib/selezione-brani'
import { sistemaCorrente, titoloConTasto } from '../../lib/scorciatoie'
import { ancoraVisibile, scorrimentoPerAncora, type Ancora } from '../../lib/sezioni-elenchi'
import { formatMinutiSecondi } from '../../lib/tempo'
import { sezioniElenchi, useSezioniVisibili } from '../../useSezioniElenchi'
import type { Apertura } from '../MenuAzioni'
import { aggiungiAPlaylist } from './azioniPlaylist'
import { Copertina } from './Copertina'
import { MenuBrano } from './MenuBrano'
import { useOrdinamento } from './useOrdinamento'
import { INTERATTIVI, useRiordinoRighe } from './useRiordinoRighe'

type Props = {
  brani: Brano[]
  /** Copertina piccola e colonna Album: servono fuori dalla pagina di un album. */
  conAlbum?: boolean
  /** La playlist che l'elenco mostra, intera (anche i brani che la libreria non ha più): le righe si riordinano a mano. */
  playlist?: Playlist
  /** Come si chiama questa vista (`brani`, `album:<id>`, `playlist:<id>`…): l'ordinamento scelto si ricorda per vista. */
  vista?: string
  /** La pagina è in «Modifica»: solo allora le righe della playlist si riordinano (trascinamento, «Sposta su/giù»). */
  inModifica?: boolean
}

/** Righe di brani come nelle app di streaming: doppio clic suona da lì in poi; clic, Cmd/Ctrl+clic e Maiusc+clic selezionano. */
export function ElencoBrani({ brani: naturali, conAlbum = false, playlist, vista, inModifica = false }: Props) {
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

  // Selezione: righe per posizione, valide finché l'elenco ha lo stesso ordine (un altro ordinamento o un brano in meno la azzerano).
  const ordineIds = ids.join('\u0000')
  const [scelta, setScelta] = useState<{ selezione: Selezione; ordine: string }>({ selezione: NESSUNA, ordine: '' })
  const selezione = scelta.ordine === ordineIds ? scelta.selezione : NESSUNA
  const scegli = (nuova: Selezione) => setScelta({ selezione: nuova, ordine: ordineIds })
  const inSelezione = (i: number) => selezione.indici.includes(i)
  /** Il gruppo di righe che un gesto sulla riga `i` prende con sé: tutta la selezione se `i` ne fa parte, altrimenti solo `i`. */
  const righeDi = (i: number) => (selezione.indici.length > 1 && inSelezione(i) ? selezione.indici : [i])
  const haSelezione = selezione.indici.length > 0

  // Riordino: la coda che suona è una copia fatta al doppio clic e non cambia; la playlist nuova vale dal prossimo avvio.
  // Con un ordinamento attivo le righe non sono nell'ordine della playlist: il riordino si spegne, come su Spotify.
  // Fuori da «Modifica» è spento: l'ordine non si sposta per sbaglio. Trascinare un brano sulla barra resta possibile.
  const ordinabile = playlist !== undefined && inModifica && brani.length > 1 && !ordinamento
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
  // Un gruppo selezionato si sposta insieme, mantenendo l'ordine relativo, e resta selezionato nel nuovo posto.
  const riordinaGruppo = async (indici: number[], posto: number) => {
    const nuova = playlist && playlistGruppoSpostata(playlist, ids, indici, posto)
    if (!nuova) return
    try {
      await salvaPlaylist(nuova)
      const spostato = spostaGruppo(ids, indici, posto)
      const ancora = selezione.ancora !== null ? indici.indexOf(selezione.ancora) : -1
      setScelta({
        selezione: { indici: spostato.indici, ancora: spostato.indici[Math.max(ancora, 0)] },
        ordine: spostato.lista.join('\u0000'),
      })
    } catch (e) {
      avviso((e as Error).message)
    }
  }
  // Lasciare una riga (o il gruppo selezionato) su una playlist della barra la aggiunge in fondo, se la playlist non ha già il brano.
  const suPlaylist = async (da: number, id: string) => {
    const bersaglio = playlistDellaLibreria.find((p) => p.id === id)
    if (!bersaglio || !brani[da]) return
    try {
      await aggiungiAPlaylist(bersaglio, righeDi(da).map((k) => brani[k].id), salvaPlaylist, avviso)
    } catch (e) {
      avviso((e as Error).message)
    }
  }
  const { trascinamento, fantasma, alPuntatoreGiu, eraTrascinamento } = useRiordinoRighe(radice, {
    riordina: ordinabile,
    onSposta: (da, a, posto) => (righeDi(da).length > 1 ? riordinaGruppo(righeDi(da), posto) : riordina(da, a)),
    inGruppo: (da) => righeDi(da).length > 1,
    onSuPlaylist: suPlaylist,
    escludi: playlist?.id,
  })
  // Mostrare o nascondere le sezioni cambia l'altezza delle righe: la prima riga visibile resta dov'era,
  // senza fidarsi dell'ancoraggio del browser (WKWebView non lo garantisce). Si misura prima del cambio.
  const sezioniVisibili = useSezioniVisibili()
  const ancora = useRef<Ancora | null>(null)
  useEffect(
    () =>
      sezioniElenchi.primaDelCambio(() => {
        ancora.current = radice.current ? misuraAncora(radice.current) : null
      }),
    [],
  )
  useLayoutEffect(() => {
    const misurata = ancora.current
    ancora.current = null
    if (misurata && radice.current) riportaAncora(radice.current, misurata)
  }, [sezioniVisibili])
  useEffect(() => {
    const indice = focoSu.current
    focoSu.current = null
    if (indice === null) return
    radice.current?.querySelectorAll('.riga:not(.testa)')[indice]?.querySelector<HTMLElement>('.menu-azioni > .icona')?.focus()
  }, [ordineIds])
  // finché c'è una selezione: Esc e un clic fuori dall'elenco la svuotano (Esc prima di uscire da «Modifica»)
  useEffect(() => {
    if (!haSelezione) return
    const svuota = () => setScelta({ selezione: NESSUNA, ordine: '' })
    const fuori = (e: PointerEvent) => {
      if (!radice.current?.contains(e.target as Node)) svuota()
    }
    document.addEventListener('pointerdown', fuori)
    const togli = registraChiusuraEsc(
      () => {
        if (!document.querySelector('[role="menu"]')) svuota()
      },
      { bloccaTasti: false },
    )
    return () => {
      document.removeEventListener('pointerdown', fuori)
      togli()
    }
  }, [haSelezione])
  const alClic = (e: React.MouseEvent, i: number) => {
    if (eraTrascinamento()) return
    if ((e.target as Element).closest(INTERATTIVI)) return
    scegli(dopoClic(selezione, i, { mod: e.metaKey || e.ctrlKey, maiusc: e.shiftKey }))
  }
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
      {playlist && inModifica && ordinamento && naturali.length > 1 && (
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
            <button
              className="icona con-icona mostra-sezioni"
              aria-label="Sezioni dei brani"
              aria-pressed={sezioniVisibili}
              title={titoloConTasto(sezioniVisibili ? 'Nascondi le sezioni' : 'Mostra le sezioni', 'sezioni-elenchi', sistemaCorrente())}
              onClick={() => sezioniElenchi.alterna()}
            >
              <IconaSezioni accese={sezioniVisibili} />
              <span>Sezioni</span>
            </button>
          </span>
          {conAlbum && intestazione('album', 'Album')}
          <span role="columnheader" className="num" aria-label="Preferito" />
          {intestazione('durata', 'Durata', 'num')}
          <span role="columnheader" aria-label="Azioni" />
        </div>
        {brani.map((b, i) => {
          const corrente = b.id === branoCorrente
          const adaptive = b.sezioni.length > 0
          const conSezioni = adaptive && sezioniVisibili
          const selezionata = inSelezione(i)
          // la riga presa si attenua (con lei tutto il gruppo, se fa parte della selezione); una linea segna dove cadrebbe
          // (sotto l'ultima se il posto è in fondo)
          const preso = trascinamento ? righeDi(trascinamento.da) : []
          const nonCambia =
            trascinamento !== null &&
            (preso.length > 1
              ? !gruppoCambia(brani.length, preso, trascinamento.posto)
              : indiceFinale(trascinamento.da, trascinamento.posto) === trascinamento.da)
          const segno =
            trascinamento === null || trascinamento.bersaglio !== null || nonCambia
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
              aria-selected={selezionata}
              className={`riga ${corrente ? 'corrente' : ''} ${selezionata ? 'selezionata' : ''} ${conSezioni ? 'con-sezioni' : ''} ${preso.includes(i) ? 'trascinata' : ''} ${segno}`}
              onPointerDown={(e) => alPuntatoreGiu(e, i)}
              // con Maiusc o Cmd/Ctrl premuto il browser non deve selezionare il testo tra le righe
              onMouseDown={(e) => {
                if ((e.shiftKey || e.metaKey || e.ctrlKey) && !(e.target as Element).closest(INTERATTIVI)) e.preventDefault()
              }}
              onClick={(e) => alClic(e, i)}
              onDoubleClick={() => suonaDa(i)}
              onContextMenu={(e) => {
                e.preventDefault()
                // il tasto destro su una riga fuori dalla selezione la sostituisce: il menu vale per quella sola
                if (!selezionata) scegli({ indici: [i], ancora: i })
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
                    {adaptive && !sezioniVisibili && <SezioniInMiniatura brano={b} />}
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
                  gruppo={
                    selezionata && selezione.indici.length > 1
                      ? { brani: selezione.indici.map((k) => brani[k]), posizioni: selezione.indici.map((k) => reali[k] ?? k) }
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
            {righeDi(trascinamento.da).length > 1 ? `${righeDi(trascinamento.da).length} brani` : brani[trascinamento.da]?.titolo}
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
          onClick={(e) => azione('sezione-brano', { id: brano.id, indice, quando: quandoDalClic(e) })}
          onDoubleClick={(e) => {
            // il doppio clic sulla riga suona il brano: sul box salta subito a quella sezione
            e.stopPropagation()
            azione('sezione-brano', { id: brano.id, indice, quando: 'subito' })
          }}
        >
          {nome}
        </button>
      ))}
    </span>
  )
}

/** Con le sezioni nascoste, dopo il titolo: una tacca per sezione, nell'ordine della scheda. A riposo bassa e tenue;
 *  la sezione che suona è alta e ciano, quella in attesa alta e ambra (l'altezza le distingue anche senza colore). */
function SezioniInMiniatura({ brano }: { brano: Brano }) {
  const { ascolto } = useComandi()
  const nome = `Adaptive, ${brano.sezioni.length} sezioni`
  return (
    <span className="sezioni-mini" role="img" aria-label={nome} title={nome}>
      {brano.sezioni.map((sezione, indice) => (
        <i key={`${sezione}-${indice}`} className={statoBox(ascolto, brano.id, indice) ?? ''} />
      ))}
    </span>
  )
}

/** Acceso: tre riquadri, come la riga delle sezioni. Spento: tre tacche, come la mappa in miniatura.
 *  La forma cambia con lo stato, così il colore non è l'unico segno. */
function IconaSezioni({ accese }: { accese: boolean }) {
  return accese ? (
    <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5">
      <rect x="1.75" y="6.75" width="4.5" height="6.5" rx="1" />
      <rect x="7.75" y="6.75" width="4.5" height="6.5" rx="1" />
      <rect x="13.75" y="6.75" width="4.5" height="6.5" rx="1" />
    </svg>
  ) : (
    <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="currentColor">
      <rect x="4.6" y="8" width="2.4" height="4.5" rx="0.6" />
      <rect x="8.8" y="8" width="2.4" height="4.5" rx="0.6" />
      <rect x="13" y="8" width="2.4" height="4.5" rx="0.6" />
    </svg>
  )
}

/** L'area che scorre attorno all'elenco: il primo antenato con `overflow-y` auto o scroll. */
function areaScorrevole(da: HTMLElement): HTMLElement | null {
  for (let nodo = da.parentElement; nodo; nodo = nodo.parentElement) {
    const verticale = getComputedStyle(nodo).overflowY
    if (verticale === 'auto' || verticale === 'scroll') return nodo
  }
  return null
}

const righeDati = (elenco: HTMLElement) => Array.from(elenco.querySelectorAll<HTMLElement>('.riga:not(.testa)'))

/** La prima riga visibile e dov'è rispetto alla cima dell'area che scorre, prima che le righe cambino altezza. */
function misuraAncora(elenco: HTMLElement): Ancora | null {
  const area = areaScorrevole(elenco)
  if (!area) return null
  return ancoraVisibile(
    righeDati(elenco).map((r) => r.getBoundingClientRect()),
    area.getBoundingClientRect().top,
  )
}

/** Dopo il cambio: scorre quanto serve perché quella riga torni dov'era. */
function riportaAncora(elenco: HTMLElement, ancora: Ancora) {
  const area = areaScorrevole(elenco)
  const riga = righeDati(elenco)[ancora.indice]
  if (!area || !riga) return
  const passo = scorrimentoPerAncora(ancora, riga.getBoundingClientRect().top, area.getBoundingClientRect().top)
  if (passo !== 0) area.scrollTop += passo
}
