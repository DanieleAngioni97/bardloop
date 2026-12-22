import type { Brano, Playlist } from '../../api'
import { useComandi } from '../../comandi'
import { useLibreria } from '../../libreria-contesto'
import { MenuAzioni, type Apertura } from '../MenuAzioni'
import { registraRecente } from '../../lib/playlist-recenti'
import { aggiungiAPlaylist } from './azioniPlaylist'
import { SottomenuPlaylist } from './SottomenuPlaylist'

type Props = {
  brano: Brano
  /** La playlist in cui si trova la riga, per offrire "Togli da questa playlist". */
  daPlaylist?: { playlist: Playlist; posizione: number }
  /** Sposta su e giù, alternativa da tastiera al trascinamento: `su` e `giu` dicono se c'è posto dove andare. */
  riordino?: { su: boolean; giu: boolean; sposta: (verso: -1 | 1) => void }
  /** Le righe selezionate, se il menu vale per più brani (almeno due, nell'ordine dell'elenco): `posizioni` sono le loro posizioni nella playlist. */
  gruppo?: { brani: Brano[]; posizioni: number[] }
  apertura: Apertura
  onApertura: (apertura: Apertura) => void
}

/** Il menu "⋯" di un brano (anche dal tasto destro sulla riga): coda, playlist, scheda, album e artista. */
export function MenuBrano({ brano, daPlaylist, riordino, gruppo, apertura, onApertura }: Props) {
  const { azione, vai, apriScheda, avviso } = useComandi()
  const libreria = useLibreria()
  const brani = gruppo?.brani ?? [brano]
  const ids = brani.map((b) => b.id)
  const piu = brani.length > 1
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

  // un'azione alla volta, nell'ordine dato: sul server ogni «riproduci dopo» si mette subito dopo il brano che suona
  const unaAlLaVolta = (nome: string, quali: string[]) => async () => {
    for (const id of quali) await azione(nome, { id })
  }

  const tolte = new Set(gruppo?.posizioni ?? [daPlaylist?.posizione])

  const aggiungiA = (p: Playlist) =>
    fai(() => aggiungiAPlaylist(p, ids, libreria.salvaPlaylist, avviso))()

  const nuovaPlaylist = fai(async () => {
    const nuova = await libreria.creaPlaylist(`Playlist ${libreria.playlist.length + 1}`, ids)
    registraRecente(nuova.id)
    vai({ tipo: 'playlist', id: nuova.id })
  })

  return (
    <MenuAzioni
      etichetta={piu ? `Altre azioni per ${brani.length} brani` : `Altre azioni per ${brano.titolo}`}
      apertura={apertura}
      onApertura={onApertura}
      classe="menu-brano"
    >
      {/* per avere i brani nell'ordine dell'elenco, ognuno subito dopo quello che suona, si danno al contrario */}
      <button role="menuitem" onClick={fai(unaAlLaVolta('riproduci-dopo', [...ids].reverse()))}>
        Riproduci dopo
      </button>
      <button role="menuitem" onClick={fai(unaAlLaVolta('accoda', ids))}>
        Metti in coda
      </button>
      {!piu && (
        <button role="menuitem" onClick={fai(() => apriScheda(brano.id))}>
          {brano.ha_scheda ? 'Modifica scheda adaptive' : 'Crea scheda adaptive'}
        </button>
      )}
      {daPlaylist && (
        <button
          role="menuitem"
          onClick={fai(() =>
            libreria.salvaPlaylist({
              ...daPlaylist.playlist,
              brani: daPlaylist.playlist.brani.filter((_, i) => !tolte.has(i)),
            }),
          )}
        >
          Togli da questa playlist
        </button>
      )}
      {riordino && !piu && (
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
      <SottomenuPlaylist ids={ids} esclusa={daPlaylist?.playlist.id} onCrea={nuovaPlaylist} onScegli={aggiungiA} />
      {!piu && <hr />}
      {!piu && brano.album_id && (
        <button role="menuitem" onClick={fai(() => vai({ tipo: 'album-dettaglio', id: brano.album_id }))}>
          Vai all'album
        </button>
      )}
      {!piu && brano.artista && (
        <button role="menuitem" onClick={fai(() => vai({ tipo: 'artista', nome: brano.artista }))}>
          Vai all'artista
        </button>
      )}
      {!piu && contenitori.map((p) => (
        <button key={p.id} role="menuitem" onClick={fai(() => vai({ tipo: 'playlist', id: p.id }))}>
          Vai a {p.nome}
        </button>
      ))}
    </MenuAzioni>
  )
}
