/** Le soundboard come gli album: raggruppate per ambientazione. */

type Tavola = { id: string; ambientazione: string | null }

/** Il gruppo delle soundboard senza ambientazione, sempre in fondo. */
export const ALTRE = 'Altre'

const chiave = (a: string | null) => (a ?? '').trim().toLocaleLowerCase('it')

/** Gruppi in ordine alfabetico, con il nome scritto come nella prima soundboard; «Altre» in fondo. */
export function perAmbientazione<T extends Tavola>(tavole: T[]): { ambientazione: string; tavole: T[] }[] {
  const gruppi = new Map<string, { ambientazione: string; tavole: T[] }>()
  for (const t of tavole) {
    const k = chiave(t.ambientazione)
    const g = gruppi.get(k) ?? { ambientazione: k ? (t.ambientazione ?? '').trim() : ALTRE, tavole: [] }
    g.tavole.push(t)
    gruppi.set(k, g)
  }
  const altre = gruppi.get('')
  gruppi.delete('')
  const ordinati = [...gruppi.values()].sort((a, b) => a.ambientazione.localeCompare(b.ambientazione, 'it'))
  return altre ? [...ordinati, altre] : ordinati
}

/** Le ambientazioni già date a qualche soundboard, da suggerire nei campi. */
export const ambientazioniUsate = (tavole: Tavola[]): string[] =>
  perAmbientazione(tavole)
    .map((g) => g.ambientazione)
    .filter((a) => a !== ALTRE)
