import { useSyncExternalStore, type ComponentType, type ReactNode } from 'react'
import type { Scheda } from './editor'

/**
 * Punti di estensione dell'editor della scheda. Un modulo registra un'`Estensione` e aggiunge,
 * senza che l'editor ne sappia il nome: voci al menu del tasto destro sull'onda, un pannello con
 * il suo pulsante nella testata, uno strato di segni sull'onda. Senza estensioni registrate
 * l'editor non mostra niente in più.
 */

/** Cosa si può fare dal menu del tasto destro: la voce è già pronta, il menu la chiama e basta. */
export type VoceExtra = {
  id: string
  etichetta: string
  /** Una nota accanto all'etichetta: dove agisce la voce */
  dettaglio?: string
  esegui: () => void
}

/** Dove è stato aperto il menu del tasto destro (sull'onda o su una riga di sezione). */
export type ContestoVoceExtra = {
  branoId: string
  /** Il punto cliccato, in secondi (agganciato alla battuta se l'aggancio è acceso); sulla riga di una sezione, il suo inizio */
  t: number
  /** Il tratto selezionato, solo se il clic cade dentro di lui */
  tratto: { da: number; a: number } | null
  /** La sezione sotto il clic: il suo segnaposto sull'onda o la sua riga nell'elenco */
  sezione: { indice: number; nome: string } | null
  /** Apre il pannello di un'estensione */
  apriPannello: (id: string) => void
}

export type PropsPannello = {
  branoId: string
  /** La bozza ha modifiche non salvate: ciò che sta sul disco è diverso dalla scheda salvata */
  sporco: boolean
}

export type PannelloExtra = {
  id: string
  etichetta: string
  icona: ReactNode
  Componente: ComponentType<PropsPannello>
}

export type PropsStrato = {
  branoId: string
  scheda: Scheda
  pixelAlSecondo: number
  apriPannello: (id: string) => void
}

export type Estensione = {
  id: string
  /**
   * Falso se la funzione non c'è (es. il server non la offre): l'estensione intera non compare, né voci
   * né pulsante né strato. Una funzione semplice, riletta a ogni disegno: quando la risposta cambia,
   * chi la conosce chiama `avvisaEstensioni()`.
   */
  disponibile?: () => boolean
  /** Le voci in più del menu del tasto destro in questo contesto (nessuna: elenco vuoto) */
  vociMenu?: (contesto: ContestoVoceExtra) => VoceExtra[]
  pannello?: PannelloExtra
  /** Disegnato dentro l'onda, in posizione assoluta: ogni segno è a `secondi * pixelAlSecondo` */
  strato?: ComponentType<PropsStrato>
}

const registrate: Estensione[] = []
let versione = 0
const ascoltatori = new Set<() => void>()

const sottoscrivi = (cb: () => void) => {
  ascoltatori.add(cb)
  return () => void ascoltatori.delete(cb)
}

/** Chi disegna le estensioni si ridisegna: è cambiato l'elenco o la risposta di un `disponibile`. */
export function avvisaEstensioni(): void {
  versione++
  ascoltatori.forEach((cb) => cb())
}

/** Registra un'estensione (con lo stesso id sostituisce la precedente); torna la funzione che la toglie. */
export function registraEstensione(estensione: Estensione): () => void {
  const posto = registrate.findIndex((e) => e.id === estensione.id)
  if (posto >= 0) registrate[posto] = estensione
  else registrate.push(estensione)
  avvisaEstensioni()
  return () => {
    // una registrazione già sostituita da una nuova non la porta via con sé
    const adesso = registrate.indexOf(estensione)
    if (adesso >= 0) registrate.splice(adesso, 1)
    avvisaEstensioni()
  }
}

export function estensioni(): readonly Estensione[] {
  return registrate
}

/** Le estensioni che dicono di esserci (senza `disponibile`: ci sono sempre). */
export function estensioniDisponibili(): Estensione[] {
  return registrate.filter((e) => e.disponibile?.() ?? true)
}

/** Per i componenti: le estensioni disponibili, con il ridisegno quando cambiano. */
export function useEstensioni(): Estensione[] {
  useSyncExternalStore(sottoscrivi, () => versione)
  return estensioniDisponibili()
}

/** Le voci in più del menu di tutte le estensioni disponibili, nell'ordine di registrazione. */
export function vociMenuExtra(contesto: ContestoVoceExtra): VoceExtra[] {
  return estensioniDisponibili().flatMap((e) => e.vociMenu?.(contesto) ?? [])
}
