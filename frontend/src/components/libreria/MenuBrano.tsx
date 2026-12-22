import type { Brano, Playlist } from '../../api'
import { useComandi } from '../../comandi'
import { useLibreria } from '../../libreria-contesto'
import { MenuAzioni, type Apertura } from '../MenuAzioni'

type Props = {
  brano: Brano
  /** La playlist in cui si trova la riga, per offrire "Togli da questa playlist". */
  daPlaylist?: { playlist: Playlist; posizione: number }
  /** Sposta su e giù, alternativa da tastiera al trascinamento: `su` e `giu` dicono se c'è posto dove andare. */
  riordino?: { su: boolean; giu: boolean; sposta: (verso: -1 | 1) => void }
  apertura: Apertura
  onApertura: (apertura: Apertura) => void
}

/** Il menu "⋯" di un brano (anche dal tasto destro sulla riga): coda, playlist, scheda, album e artista. */
export function MenuBrano({ brano, daPlaylist, riordino, apertura, onApertura }: Props) {
  const { azione, vai, apriScheda, avviso } = useComandi()
  const libreria = useLibreria()
  // le playlist che contengono il brano, tranne quella in cui lo si sta guardando
  const contenitori = libreria.playlist.filter(
    (p) => p.id !== daPlaylist?.playlist.id && p.brani.includes(brano.id),
  )

  const fai = (lavoro: () => unknown) => async () => {
    try {
      await lavoro()
    } catch (e) {
      avviso((e as Error).message)
    }
  }

  const aggiungiA = (p: Playlist) =>
    fai(async () => {
      await libreria.salvaPlaylist({ ...p, brani: [...p.brani, brano.id] })
      avviso(`Aggiunto a ${p.nome}`)
    })

  const nuovaPlaylist = fai(async () => {
    const nuova = await libreria.creaPlaylist(`Playlist ${libreria.playlist.length + 1}`, [brano.id])
    vai({ tipo: 'playlist', id: nuova.id })
  })

  return (
    <MenuAzioni etichetta={`Altre azioni per ${brano.titolo}`} apertura={apertura} onApertura={onApertura}>
      <button role="menuitem" onClick={fai(() => azione('riproduci-dopo', { id: brano.id }))}>
        Riproduci dopo
      </button>
      <button role="menuitem" onClick={fai(() => azione('accoda', { id: brano.id }))}>
        Metti in coda
      </button>
      <button role="menuitem" onClick={fai(() => apriScheda(brano.id))}>
        {brano.ha_scheda ? 'Modifica scheda adaptive' : 'Crea scheda adaptive'}
      </button>
      {daPlaylist && (
        <button
          role="menuitem"
          onClick={fai(() =>
            libreria.salvaPlaylist({
              ...daPlaylist.playlist,
              brani: daPlaylist.playlist.brani.filter((_, i) => i !== daPlaylist.posizione),
            }),
          )}
        >
          Togli da questa playlist
        </button>
      )}
      {riordino && (
        <>
          <button
            role="menuitem"
            aria-disabled={riordino.su ? undefined : true}
            onClick={() => riordino.sposta(-1)}
          >
            Sposta su
          </button>
          <button
            role="menuitem"
            aria-disabled={riordino.giu ? undefined : true}
            onClick={() => riordino.sposta(1)}
          >
            Sposta giù
          </button>
        </>
      )}
      <hr />
      <p className="menu-gruppo">Aggiungi a playlist</p>
      {libreria.playlist
        .filter((p) => p.id !== daPlaylist?.playlist.id)
        .map((p) => (
          <button key={p.id} role="menuitem" onClick={aggiungiA(p)}>
            {p.nome}
          </button>
        ))}
      <button role="menuitem" onClick={nuovaPlaylist}>
        Nuova playlist con questo brano
      </button>
      <hr />
      {brano.album_id && (
        <button role="menuitem" onClick={fai(() => vai({ tipo: 'album-dettaglio', id: brano.album_id }))}>
          Vai all'album
        </button>
      )}
      {brano.artista && (
        <button role="menuitem" onClick={fai(() => vai({ tipo: 'artista', nome: brano.artista }))}>
          Vai all'artista
        </button>
      )}
      {contenitori.map((p) => (
        <button key={p.id} role="menuitem" onClick={fai(() => vai({ tipo: 'playlist', id: p.id }))}>
          Vai a {p.nome}
        </button>
      ))}
    </MenuAzioni>
  )
}
