import type { Playlist } from '../../api'
import { useComandi } from '../../comandi'
import { useLibreria } from '../../libreria-contesto'

/** Rinomina ed elimina una playlist: le stesse dalla pagina della playlist e dalla barra laterale. */
export function useAzioniPlaylist() {
  const libreria = useLibreria()
  const { avviso } = useComandi()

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

  return { rinomina, elimina }
}
