import type { Playlist } from '../../api'
import { useComandi } from '../../comandi'
import { useLibreria } from '../../libreria-contesto'
import { registraRecente } from '../../lib/playlist-recenti'

/** Crea, rinomina ed elimina una playlist: le stesse dalla pagina della playlist, dalla griglia e dalla barra laterale. */
export function useAzioniPlaylist() {
  const libreria = useLibreria()
  const { avviso, vai } = useComandi()

  /** Crea una playlist con un nome provvisorio e la apre. */
  const nuova = async () => {
    try {
      const p = await libreria.creaPlaylist(`Playlist ${libreria.playlist.length + 1}`)
      vai({ tipo: 'playlist', id: p.id })
    } catch (e) {
      avviso((e as Error).message)
    }
  }

  const rinomina = async (p: Playlist, nome: string) => {
    const nuovo = nome.trim()
    if (!nuovo || nuovo === p.nome) return
    try {
      await libreria.salvaPlaylist({ ...p, nome: nuovo })
    } catch (e) {
      avviso((e as Error).message)
    }
  }

  /** Chiede conferma; vero se la playlist è stata eliminata. */
  const elimina = async (p: Playlist): Promise<boolean> => {
    if (!window.confirm(`Eliminare la playlist "${p.nome}"? I brani restano nella libreria.`)) return false
    try {
      await libreria.eliminaPlaylist(p.id)
      return true
    } catch (e) {
      avviso((e as Error).message)
      return false
    }
  }

  return { nuova, rinomina, elimina }
}

/**
 * Aggiunge in fondo alla playlist i brani che non ha già, nell'ordine dato, e avvisa di cosa è successo.
 * Se non c'è niente da aggiungere non chiama il server. Gli errori di `salva` arrivano a chi chiama.
 * I doppioni che la playlist ha già non si toccano: restano rinominabili e riordinabili.
 */
export async function aggiungiAPlaylist(
  playlist: Playlist,
  ids: string[],
  salva: (p: Playlist) => Promise<unknown>,
  avviso: (testo: string) => void,
): Promise<void> {
  const presenti = new Set(playlist.brani)
  const richiesti = [...new Set(ids)]
  const nuovi = richiesti.filter((id) => !presenti.has(id))
  const giaPresenti = richiesti.length - nuovi.length

  if (nuovi.length === 0) {
    avviso(richiesti.length === 1 ? `Già in ${playlist.nome}` : `Erano già tutti in ${playlist.nome}`)
    return
  }
  await salva({ ...playlist, brani: [...playlist.brani, ...nuovi] })
  // vale per ogni strada: menu del brano, trascinamento sulla barra laterale, coda
  registraRecente(playlist.id)
  const aggiunti = nuovi.length === 1 ? `Aggiunto a ${playlist.nome}` : `${nuovi.length} aggiunti a ${playlist.nome}`
  if (giaPresenti === 0) return avviso(aggiunti)
  avviso(`${aggiunti}, ${giaPresenti === 1 ? '1 era già presente' : `${giaPresenti} erano già presenti`}`)
}
