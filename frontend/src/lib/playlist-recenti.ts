import type { Playlist } from '../api'
import { preferenze } from './preferenze'

/** Una sola preferenza: gli id delle playlist a cui si è aggiunto un brano, dalla più recente (testo JSON). */
export const CHIAVE_RECENTI = 'lettore.playlistRecenti'

/** Quante playlist «usate di recente» mostra il sottomenu «Aggiungi alla playlist». */
export const MAX_RECENTI_MOSTRATE = 5

/** Quante se ne ricordano: qualcuna in più di quelle mostrate, per quando una viene eliminata. */
const MAX_RICORDATE = 10

/** Gli id salvati, dal più recente; un testo mancante o rovinato vale come vuoto. */
export function idRecenti(testo: string | null): string[] {
  if (!testo) return []
  try {
    const dati: unknown = JSON.parse(testo)
    return Array.isArray(dati) ? dati.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}

/** Il testo da salvare con la playlist `id` in cima (se c'era già risale, senza doppioni). */
export function conRecente(testo: string | null, id: string): string {
  const altri = idRecenti(testo).filter((x) => x !== id)
  return JSON.stringify([id, ...altri].slice(0, MAX_RICORDATE))
}

/**
 * Le playlist del sottomenu in due gruppi: «Usate di recente» (al massimo cinque, in ordine di uso) e le altre,
 * nell'ordine della barra laterale. Quella indicata in `esclusa` (la playlist che si sta guardando) non compare;
 * una recente che non esiste più si salta.
 */
export function gruppiPlaylist(
  tutte: Playlist[],
  recenti: string[],
  esclusa?: string,
): { recenti: Playlist[]; altre: Playlist[] } {
  const candidate = tutte.filter((p) => p.id !== esclusa)
  const perId = new Map(candidate.map((p) => [p.id, p]))
  const ultime = recenti
    .map((id) => perId.get(id))
    .filter((p): p is Playlist => p !== undefined)
    .slice(0, MAX_RECENTI_MOSTRATE)
  const scelte = new Set(ultime.map((p) => p.id))
  return { recenti: ultime, altre: candidate.filter((p) => !scelte.has(p.id)) }
}

/** Gli id di adesso, dalle preferenze. */
export const leggiRecenti = (): string[] => idRecenti(preferenze.leggi(CHIAVE_RECENTI))

/** Segna la playlist come usata ora: va in cima alle recenti. */
export function registraRecente(id: string): void {
  preferenze.scrivi(CHIAVE_RECENTI, conRecente(preferenze.leggi(CHIAVE_RECENTI), id))
}
