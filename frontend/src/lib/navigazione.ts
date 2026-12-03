/** Dove si è nell'app, con Indietro e Avanti come in un browser. */
export type Pagina =
  | { tipo: 'album' }
  | { tipo: 'album-dettaglio'; id: string }
  | { tipo: 'artisti' }
  | { tipo: 'artista'; nome: string }
  | { tipo: 'brani' }
  | { tipo: 'cerca' }
  | { tipo: 'preferiti' }
  | { tipo: 'playlist'; id: string }
  | { tipo: 'soundboard-tutte' }
  | { tipo: 'soundboard'; id: string; nuova?: boolean }
  | { tipo: 'coda' }
  | { tipo: 'impostazioni' }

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
