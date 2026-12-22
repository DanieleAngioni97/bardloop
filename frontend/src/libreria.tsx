import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, type Album, type Brano, type Playlist } from './api'
import { Contesto, type Libreria } from './libreria-contesto'

/** `pronta`: la prima scansione del server è finita (all'avvio gira in background). */
type Props = { avviso: (testo: string) => void; pronta: boolean; children: ReactNode }

export function LibreriaProvider({ avviso, pronta, children }: Props) {
  const [brani, setBrani] = useState<Brano[]>([])
  const [album, setAlbum] = useState<Album[]>([])
  const [playlist, setPlaylist] = useState<Playlist[]>([])
  const [preferiti, setPreferiti] = useState<string[]>([])
  const [caricata, setCaricata] = useState(false)

  const aggiorna = useCallback(
    () =>
      Promise.all([api.brani(), api.album(), api.playlist(), api.preferiti()])
        .then(([b, a, p, f]) => {
          setBrani(b)
          setAlbum(a)
          setPlaylist(p)
          setPreferiti(f)
          setCaricata(true)
        })
        .catch((e: Error) => avviso(e.message)),
    [avviso],
  )

  useEffect(() => {
    if (pronta) aggiorna()
  }, [pronta, aggiorna])

  const valore = useMemo<Libreria>(() => {
    const ricaricaPlaylist = async () => setPlaylist(await api.playlist())
    return {
      brani,
      perId: new Map(brani.map((b) => [b.id, b])),
      album,
      playlist,
      preferiti,
      caricata,
      aggiorna,
      scansiona: async () => {
        const { brani: n } = await api.scansiona()
        await aggiorna()
        return n
      },
      alternaPreferito: async (id) => {
        const lista = preferiti.includes(id) ? await api.togliPreferito(id) : await api.aggiungiPreferito(id)
        setPreferiti(lista)
        setBrani((tutti) => tutti.map((b) => (b.id === id ? { ...b, preferito: lista.includes(id) } : b)))
      },
      creaPlaylist: async (nome, ids = []) => {
        const nuova = await api.creaPlaylist(nome, ids)
        await ricaricaPlaylist()
        return nuova
      },
      salvaPlaylist: async (p) => {
        // l'elenco mostra subito l'ordine nuovo (un brano trascinato non deve tornare indietro per un attimo);
        // se il server rifiuta, si rilegge quello vero e l'errore arriva a chi ha chiamato
        setPlaylist((tutte) => tutte.map((x) => (x.id === p.id ? p : x)))
        try {
          await api.salvaPlaylist(p)
        } catch (e) {
          await ricaricaPlaylist().catch(() => {})
          throw e
        }
        await ricaricaPlaylist()
      },
      eliminaPlaylist: async (id) => {
        await api.eliminaPlaylist(id)
        await ricaricaPlaylist()
      },
    }
  }, [brani, album, playlist, preferiti, caricata, aggiorna])

  return <Contesto.Provider value={valore}>{children}</Contesto.Provider>
}
