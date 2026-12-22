import type { Brano } from '../api'

export type Artista = { nome: string; brani: string[]; album: string[]; copertina: string }

const confronta = new Intl.Collator('it', { sensitivity: 'base' }).compare

/** Artisti dei brani (non degli album: in una colonna sonora ognuno ha il suo). */
export function artisti(brani: Brano[]): Artista[] {
  const perNome = new Map<string, Artista>()
  for (const b of brani) {
    if (!b.artista) continue
    const a = perNome.get(b.artista) ?? { nome: b.artista, brani: [], album: [], copertina: b.id }
    a.brani.push(b.id)
    if (b.album_id && !a.album.includes(b.album_id)) a.album.push(b.album_id)
    perNome.set(b.artista, a)
  }
  return [...perNome.values()].sort((x, y) => confronta(x.nome, y.nome))
}

export const conteggio = (n: number) => (n === 1 ? '1 brano' : `${n} brani`)

/** "3 min", "1 h 12 min": la durata di una raccolta, come nelle intestazioni di Spotify. */
export function durataTotale(brani: Brano[]): string {
  const minuti = Math.round(brani.reduce((s, b) => s + b.durata_s, 0) / 60)
  const ore = Math.floor(minuti / 60)
  return ore > 0 ? `${ore} h ${minuti % 60} min` : `${minuti} min`
}

const semplice = (testo: string) =>
  testo.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('it')

/** Brani che contengono tutte le parole cercate, in titolo, artista o album. */
export function cerca(brani: Brano[], testo: string): Brano[] {
  const parole = semplice(testo).split(/\s+/).filter(Boolean)
  if (parole.length === 0) return brani
  return brani.filter((b) => {
    const dove = semplice(`${b.titolo} ${b.artista} ${b.album}`)
    return parole.every((p) => dove.includes(p))
  })
}
