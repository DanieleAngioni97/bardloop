import { GRUPPO_EDITOR } from './scorciatoie'

/** Dove si è nell'app, con Indietro e Avanti come in un browser. */
export type Pagina =
  | { tipo: 'album' }
  | { tipo: 'album-dettaglio'; id: string }
  | { tipo: 'artisti' }
  | { tipo: 'artista'; nome: string }
  | { tipo: 'brani' }
  | { tipo: 'cerca' }
  | { tipo: 'preferiti' }
  | { tipo: 'playlist-tutte' }
  | { tipo: 'playlist'; id: string }
  | { tipo: 'soundboard-tutte' }
  | { tipo: 'soundboard'; id: string; nuova?: boolean; cerca?: boolean }
  | { tipo: 'coda' }
  | { tipo: 'impostazioni'; gruppo?: string }

export type Navigazione = { pagine: Pagina[]; indice: number }

const uguali = (a: Pagina, b: Pagina) => JSON.stringify(a) === JSON.stringify(b)

export const inizio = (pagina: Pagina): Navigazione => ({ pagine: [pagina], indice: 0 })

export function vai(n: Navigazione, pagina: Pagina): Navigazione {
  if (uguali(n.pagine[n.indice], pagina)) return n
  const pagine = [...n.pagine.slice(0, n.indice + 1), pagina]
  return { pagine, indice: pagine.length - 1 }
}

export const indietro = (n: Navigazione): Navigazione =>
  n.indice > 0 ? { ...n, indice: n.indice - 1 } : n

export const avanti = (n: Navigazione): Navigazione =>
  n.indice < n.pagine.length - 1 ? { ...n, indice: n.indice + 1 } : n

/** L'icona delle scorciatoie dell'editor: Impostazioni, sul primo gruppo dell'editor. */
export const PAGINA_SCORCIATOIE_EDITOR: Pagina = { tipo: 'impostazioni', gruppo: GRUPPO_EDITOR }

/**
 * Cosa fare dell'editor della scheda quando la navigazione cambia. L'editor non è una pagina:
 * sta sopra quella da cui è partito. Dall'icona delle scorciatoie resta sospeso (con le modifiche
 * non salvate) mentre si guarda Impostazioni; `sospeso` è l'indice di quella pagina. Tornandoci
 * con Indietro l'editor riprende; qualunque altra destinazione lo lascia (con la conferma di chi
 * ha modifiche non salvate).
 */
export function esitoEditor(sospeso: number | null, dopo: Navigazione): 'riprendi' | 'lascia' {
  return sospeso !== null && dopo.indice === sospeso ? 'riprendi' : 'lascia'
}
