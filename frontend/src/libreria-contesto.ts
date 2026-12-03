import { createContext, useContext } from 'react'
import type { Album, Brano, Playlist } from './api'

/** Brani, album, playlist e preferiti, caricati una volta e condivisi da tutte le viste. */
export type Libreria = {
  brani: Brano[]
  perId: Map<string, Brano>
  album: Album[]
  playlist: Playlist[]
  preferiti: string[]
  caricata: boolean
  aggiorna: () => Promise<void>
  scansiona: () => Promise<number>
  alternaPreferito: (id: string) => Promise<void>
  creaPlaylist: (nome: string, brani?: string[]) => Promise<Playlist>
  salvaPlaylist: (p: Playlist) => Promise<void>
  eliminaPlaylist: (id: string) => Promise<void>
}

export const Contesto = createContext<Libreria | null>(null)

export function useLibreria(): Libreria {
  const libreria = useContext(Contesto)
  if (!libreria) throw new Error('useLibreria fuori da LibreriaProvider')
  return libreria
}
