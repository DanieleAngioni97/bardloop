import { useEffect, useRef, useState } from 'react'
import type { Album, Brano, Playlist } from '../../api'
import { useComandi } from '../../comandi'
import { useLibreria } from '../../libreria-contesto'
import { registraChiusuraEsc } from '../../lib/chiusuraEsc'
import { artisti, cerca, conteggio, durataTotale } from '../../lib/libreria'
import { useAzioniPlaylist } from './azioniPlaylist'
import { CampoNome } from './CampoNome'
import { Copertina, Mosaico } from './Copertina'
import { ElencoBrani } from './ElencoBrani'
import { Intestazione } from './Intestazione'
import { MenuPlaylist } from './MenuPlaylist'
import type { Apertura } from '../MenuAzioni'

function PulsantePlay({ brani, etichetta }: { brani: Brano[]; etichetta: string }) {
  const { azione } = useComandi()
  return (
    <button
      className="play-grande"
      disabled={brani.length === 0}
      aria-label={etichetta}
      title={etichetta}
      onClick={() => azione('suona-coda', { ids: brani.map((b) => b.id), indice: 0 })}
    >
      ▶
    </button>
  )
}

function Vuoto({ testo }: { testo: string }) {
  return <p className="vuoto">{testo}</p>
}

/** Griglia di copertine: clic apre l'album, il tasto play lo suona subito. */
export function GrigliaAlbum({ album }: { album: Album[] }) {
  const { vai, azione } = useComandi()
  return (
    <ul className="griglia">
      {album.map((a) => (
        <li key={a.id} className="scheda-album">
          <button className="apri" onClick={() => vai({ tipo: 'album-dettaglio', id: a.id })}>
            <Copertina id={a.copertina} titolo={a.titolo} />
            <span className="nome">{a.titolo}</span>
            <span className="sotto">{a.artista || 'Artista sconosciuto'}</span>
          </button>
          <button
            className="play-grande sovrapposto"
            aria-label={`Suona ${a.titolo}`}
            onClick={() => azione('suona-coda', { ids: a.brani, indice: 0 })}
          >
            ▶
          </button>
        </li>
      ))}
    </ul>
  )
}

function Testa({ titolo, children }: { titolo: string; children?: React.ReactNode }) {
  return (
    <header className="vista-testa">
      <h1>{titolo}</h1>
      {children}
    </header>
  )
}

export function PaginaAlbumTutti() {
  const { album, caricata, scansiona } = useLibreria()
  const { avviso } = useComandi()
  const aggiorna = async () => {
    try {
      avviso(`Libreria aggiornata: ${await scansiona()} brani`)
    } catch (e) {
      avviso((e as Error).message)
    }
  }
  return (
    <section className="vista">
      <Testa titolo="Album">
        <button onClick={aggiorna} title="Rilegge la cartella della musica">
          Aggiorna libreria
        </button>
      </Testa>
      <GrigliaAlbum album={album} />
      {!caricata && (
        <Vuoto testo="Leggo la cartella della musica… Se macOS chiede di accedere ad Apple Music, premi Consenti." />
      )}
      {caricata && album.length === 0 && (
        <Vuoto testo="Nessun album. Scegli la cartella della musica in Impostazioni, poi premi Aggiorna libreria." />
      )}
    </section>
  )
}

export function PaginaAlbum({ id }: { id: string }) {
  const { album, perId } = useLibreria()
  const { vai } = useComandi()
  const a = album.find((x) => x.id === id)
  if (!a) return <Vuoto testo="Questo album non è più nella libreria." />
  const brani = a.brani.flatMap((b) => perId.get(b) ?? [])
  return (
    <section className="vista">
      <Intestazione
        tipo="Album"
        titolo={a.titolo}
        colore={a.copertina}
        copertina={<Copertina id={a.copertina} titolo={a.titolo} className="grande" />}
        dettagli={
          <>
            {a.artista && artisti(brani).some((x) => x.nome === a.artista) ? (
              <button className="link forte" onClick={() => vai({ tipo: 'artista', nome: a.artista })}>
                {a.artista}
              </button>
            ) : (
              <strong>{a.artista}</strong>
            )}
            <span>{conteggio(brani.length)}</span>
            <span>{durataTotale(brani)}</span>
          </>
        }
      >
        <PulsantePlay brani={brani} etichetta={`Suona ${a.titolo}`} />
      </Intestazione>
      <ElencoBrani brani={brani} vista={`album:${id}`} />
    </section>
  )
}

export function PaginaArtisti() {
  const { brani } = useLibreria()
  const { vai } = useComandi()
  return (
    <section className="vista">
      <Testa titolo="Artisti" />
      <ul className="griglia">
        {artisti(brani).map((a) => (
          <li key={a.nome} className="scheda-album artista">
            <button className="apri" onClick={() => vai({ tipo: 'artista', nome: a.nome })}>
              <Copertina id={a.copertina} titolo={a.nome} className="tonda" />
              <span className="nome">{a.nome}</span>
              <span className="sotto">{conteggio(a.brani.length)}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function PaginaArtista({ nome }: { nome: string }) {
  const { brani, album } = useLibreria()
  const suoi = brani.filter((b) => b.artista === nome)
  const ids = new Set(suoi.map((b) => b.album_id))
  return (
    <section className="vista">
      <Intestazione
        tipo="Artista"
        titolo={nome}
        colore={suoi[0]?.id ?? null}
        copertina={<Copertina id={suoi[0]?.id ?? null} titolo={nome} className="grande tonda" />}
        dettagli={<span>{conteggio(suoi.length)}</span>}
      >
        <PulsantePlay brani={suoi} etichetta={`Suona ${nome}`} />
      </Intestazione>
      <h2 className="sezione-titolo">Brani</h2>
      <ElencoBrani brani={suoi} conAlbum vista={`artista:${nome}`} />
      <h2 className="sezione-titolo">Compare in</h2>
      <GrigliaAlbum album={album.filter((a) => ids.has(a.id))} />
    </section>
  )
}

export function PaginaBrani() {
  const { brani } = useLibreria()
  return (
    <section className="vista">
      <Testa titolo="Brani" />
      <ElencoBrani brani={brani} conAlbum vista="brani" />
    </section>
  )
}

export function PaginaCerca({ testo }: { testo: string }) {
  const { brani, album } = useLibreria()
  const trovati = cerca(brani, testo)
  const ids = new Set(trovati.map((b) => b.album_id))
  const dischi = album.filter((a) => ids.has(a.id))
  return (
    <section className="vista">
      <Testa titolo={testo.trim() ? `Risultati per "${testo.trim()}"` : 'Cerca'} />
      {!testo.trim() && <Vuoto testo="Scrivi un titolo, un artista o un album nella casella qui sopra." />}
      {testo.trim() && trovati.length === 0 && <Vuoto testo="Nessun brano corrisponde alla ricerca." />}
      {dischi.length > 0 && (
        <>
          <h2 className="sezione-titolo">Album</h2>
          <GrigliaAlbum album={dischi} />
        </>
      )}
      {testo.trim() && trovati.length > 0 && (
        <>
          <h2 className="sezione-titolo">Brani</h2>
          <ElencoBrani brani={trovati} conAlbum vista="cerca" />
        </>
      )}
    </section>
  )
}

export function PaginaPreferiti() {
  const { preferiti, perId, caricata } = useLibreria()
  const brani = preferiti.flatMap((id) => perId.get(id) ?? [])
  return (
    <section className="vista">
      <Intestazione
        tipo="Playlist"
        titolo="Brani preferiti"
        colore={null}
        copertina={
          <div className="copertina grande preferiti" aria-hidden="true">
            ♥
          </div>
        }
        dettagli={
          <>
            <span>{conteggio(brani.length)}</span>
            <span>{durataTotale(brani)}</span>
          </>
        }
      >
        <PulsantePlay brani={brani} etichetta="Suona i preferiti" />
      </Intestazione>
      <ElencoBrani brani={brani} conAlbum vista="preferiti" />
      {caricata && brani.length === 0 && <Vuoto testo="Tocca il cuore accanto a un brano per ritrovarlo qui." />}
    </section>
  )
}

/** Ogni playlist riparte fuori da «Modifica»: lo stato non si ricorda, né passando da una playlist all'altra. */
export function PaginaPlaylist({ id }: { id: string }) {
  return <PaginaPlaylistAperta key={id} id={id} />
}

function PaginaPlaylistAperta({ id }: { id: string }) {
  const libreria = useLibreria()
  const { vai } = useComandi()
  const { rinomina } = useAzioniPlaylist()
  const p = libreria.playlist.find((x) => x.id === id)
  // «Modifica» sblocca il riordino dei brani; la rinomina è un campo a parte, aperto anche dal menu «⋯»
  const [inModifica, setInModifica] = useState(false)
  const [inRinomina, setInRinomina] = useState(false)
  const rinominando = useRef(false)
  useEffect(() => {
    rinominando.current = inRinomina
  })
  const [menu, setMenu] = useState<Apertura>(null)
  // Esc esce dalla modifica, prima di sfumare i suoni; un menu o il campo del nome aperti lo hanno già per sé
  useEffect(() => {
    if (!inModifica) return
    return registraChiusuraEsc(
      () => {
        if (rinominando.current || document.querySelector('[role="menu"]')) return
        setInModifica(false)
      },
      { bloccaTasti: false },
    )
  }, [inModifica])
  if (!p) return <Vuoto testo="Questa playlist non esiste più." />
  const brani = p.brani.flatMap((b) => libreria.perId.get(b) ?? [])
  const mancanti = p.brani.length - brani.length
  const copertine = [...new Set(brani.map((b) => b.album_id))].flatMap((a) => brani.find((b) => b.album_id === a)?.id ?? [])

  return (
    <section className="vista">
      <Intestazione
        tipo="Playlist"
        titolo={p.nome}
        colore={copertine[0] ?? null}
        copertina={<Mosaico ids={copertine} titolo={p.nome} className="grande" />}
        dettagli={
          <>
            <span>{conteggio(brani.length)}</span>
            <span>{durataTotale(brani)}</span>
            {mancanti > 0 && <span>{mancanti} non più nella libreria</span>}
          </>
        }
      >
        <PulsantePlay brani={brani} etichetta={`Suona ${p.nome}`} />
        {inRinomina ? (
          <CampoNome
            iniziale={p.nome}
            onFine={(nome) => {
              setInRinomina(false)
              if (nome !== null) rinomina(p, nome)
            }}
          />
        ) : (
          inModifica && <button onClick={() => setInRinomina(true)}>Rinomina</button>
        )}
        <button
          title={inModifica ? undefined : 'Riordina i brani e rinomina la playlist'}
          onClick={() => setInModifica(!inModifica)}
        >
          {inModifica ? 'Fine' : 'Modifica'}
        </button>
        <MenuPlaylist
          playlist={p}
          apertura={menu}
          onApertura={setMenu}
          onRinomina={() => setInRinomina(true)}
          dopoElimina={() => vai({ tipo: 'album' })}
        />
      </Intestazione>
      <ElencoBrani brani={brani} conAlbum playlist={p} vista={`playlist:${p.id}`} inModifica={inModifica} />
      {brani.length === 0 && (
        <Vuoto testo={'Vuota: aggiungi brani dal menu "⋯" accanto a ogni brano, alla voce Aggiungi a playlist.'} />
      )}
    </section>
  )
}

/** Le copertine del mosaico: un brano per album, come nella barra laterale e nella pagina della playlist. */
function copertineDi(p: Playlist, perId: Map<string, Brano>): string[] {
  const brani = p.brani.flatMap((id) => perId.get(id) ?? [])
  return [...new Set(brani.map((b) => b.album_id))].flatMap((a) => brani.find((b) => b.album_id === a)?.id ?? [])
}

function SchedaPlaylist({ p }: { p: Playlist }) {
  const { vai, azione } = useComandi()
  const { perId } = useLibreria()
  const { rinomina } = useAzioniPlaylist()
  const [menu, setMenu] = useState<Apertura>(null)
  const [inRinomina, setInRinomina] = useState(false)
  const copertine = copertineDi(p, perId)
  const ids = p.brani.filter((id) => perId.has(id))
  const copertina = copertine.length ? (
    <Mosaico ids={copertine} titolo={p.nome} />
  ) : (
    <Copertina id={null} titolo={p.nome} />
  )
  return (
    <li
      className="scheda-album"
      data-playlist-id={p.id}
      onContextMenu={(e) => {
        e.preventDefault()
        setMenu({ x: e.clientX, y: e.clientY })
      }}
    >
      {inRinomina ? (
        <div className="apri">
          {copertina}
          <CampoNome
            iniziale={p.nome}
            className="nome-in-modifica"
            onFine={(nome) => {
              setInRinomina(false)
              if (nome !== null) rinomina(p, nome)
            }}
          />
          <span className="sotto">{conteggio(p.brani.length)}</span>
        </div>
      ) : (
        <button className="apri" onClick={() => vai({ tipo: 'playlist', id: p.id })}>
          {copertina}
          <span className="nome">{p.nome}</span>
          <span className="sotto">{conteggio(p.brani.length)}</span>
        </button>
      )}
      <button
        className="play-grande sovrapposto"
        aria-label={`Suona ${p.nome}`}
        disabled={ids.length === 0}
        onClick={() => azione('suona-coda', { ids, indice: 0 })}
      >
        ▶
      </button>
      <div className="card-menu">
        <MenuPlaylist
          playlist={p}
          apertura={menu}
          onApertura={setMenu}
          onRinomina={() => setInRinomina(true)}
          dopoElimina={() => {}}
        />
      </div>
    </li>
  )
}

/** Tutte le playlist in griglia, come gli album; stesso ordine della barra laterale. */
export function PaginaPlaylistTutte() {
  const { playlist, caricata } = useLibreria()
  const { nuova } = useAzioniPlaylist()
  return (
    <section className="vista">
      <Testa titolo="Playlist">
        <button onClick={nuova} title="Crea una playlist vuota">
          Nuova playlist
        </button>
      </Testa>
      <ul className="griglia">
        {playlist.map((p) => (
          <SchedaPlaylist key={p.id} p={p} />
        ))}
      </ul>
      {caricata && playlist.length === 0 && (
        <Vuoto testo={'Nessuna playlist. Premi "Nuova playlist" per crearne una, poi aggiungi brani dal menu "⋯" accanto a ogni brano.'} />
      )}
    </section>
  )
}
