import { createContext, useContext } from 'react'
import type { Soundboard, StatoFile, StatoSoundboard, Variante } from './lib/soundboard'

/**
 * Quello che la pagina aperta dà al provider: se è in Modifica (i riquadri non suonano) e i suoi
 * tasti (Mod+E, Annulla, Canc…), che vengono prima di quelli dei riquadri e del lettore.
 */
export type GestorePagina = { modifica: boolean; tasto: (e: KeyboardEvent) => boolean }

/** Soundboard salvate e quella che suona ora, condivise tra la sua pagina e la barra del lettore. */
export type SoundboardApi = {
  tavole: Soundboard[]
  /** La soundboard che suona (al massimo una alla volta) */
  attiva: string | null
  stato: StatoSoundboard
  /** Stato di ogni file nel motore: un riquadro con il file mancante non suona */
  file: Record<string, StatoFile>
  ora_ms: number
  volume: number
  musicaAbbassata: boolean
  setVolume: (volume: number) => void
  /** Copia il file tra i suoni sul server; risponde con il nome scelto e la durata */
  registraFile: (file: File) => Promise<Variante>
  /** Copia l'immagine di un riquadro tra i suoni sul server; risponde con il nome scelto */
  registraImmagine: (file: File) => Promise<string>
  premi: (tavola: string, suono: string) => void
  scena: (tavola: string, scena: string) => void
  volumeSuono: (tavola: string, suono: string, volume: number) => void
  /** Sfuma tutti i suoni; `subito` li ferma senza dissolvenza */
  fermaTutto: (subito?: boolean) => void
  sfumaFino: number
  chiudi: () => void
  salva: (tavola: Soundboard) => void
  /** Cambia la soundboard com'è adesso (dopo un'attesa, la copia in mano può essere vecchia) */
  aggiorna: (id: string, cambia: (tavola: Soundboard) => Soundboard) => void
  avviso: (testo: string) => void
  /** senza nome, «Soundboard N» */
  crea: (dati?: { nome?: string; ambientazione?: string }) => Promise<Soundboard>
  elimina: (id: string) => void
  /** La pagina aperta registra il suo gestore dei tasti, che il provider chiama per primo; restituisce come toglierlo */
  registraPagina: (gestore: GestorePagina) => () => void
}

export const SoundboardContesto = createContext<SoundboardApi | null>(null)

export function useSoundboard(): SoundboardApi {
  const sb = useContext(SoundboardContesto)
  if (!sb) throw new Error('useSoundboard fuori da SoundboardProvider')
  return sb
}
