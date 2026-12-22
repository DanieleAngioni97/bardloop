/** Tap tempo: dai tempi (ms) dei tocchi sul tasto ricava il BPM, scartando i tocchi fuori scala. */

/** Dopo tanto senza tocchi, il tocco successivo ricomincia la misura. */
export const PAUSA_AZZERA_MS = 2000
export const TOCCHI_MINIMI = 4

/** Si tengono solo gli ultimi tocchi: il tempo di chi batte da un minuto non è più quello dell'inizio. */
const TOCCHI_MASSIMI = 16
/** Un intervallo fuori da questa fascia attorno alla mediana è un tocco saltato o doppio. */
const FASCIA_MIN = 0.65
const FASCIA_MAX = 1.35

/** I tocchi dopo averne aggiunto uno a `ora`; una pausa lunga azzera quelli di prima. */
export function aggiungiTocco(tocchi: number[], ora: number): number[] {
  const ultimo = tocchi[tocchi.length - 1]
  const base = ultimo !== undefined && ora - ultimo > PAUSA_AZZERA_MS ? [] : tocchi
  return [...base, ora].slice(-TOCCHI_MASSIMI)
}

const mediana = (valori: number[]) => {
  const ordinati = [...valori].sort((a, b) => a - b)
  const meta = Math.floor(ordinati.length / 2)
  return ordinati.length % 2 ? ordinati[meta] : (ordinati[meta - 1] + ordinati[meta]) / 2
}

/**
 * Il BPM dei tocchi, o null se sono pochi o non hanno un tempo. Gli intervalli lontani dalla mediana
 * (un tocco saltato li raddoppia, uno doppio li dimezza) si scartano; il resto si media.
 */
export function bpmDaTocchi(tocchi: number[]): number | null {
  if (tocchi.length < TOCCHI_MINIMI) return null
  const intervalli = tocchi.slice(1).map((t, i) => t - tocchi[i])
  const centro = mediana(intervalli)
  if (centro <= 0) return null
  const buoni = intervalli.filter((x) => x >= centro * FASCIA_MIN && x <= centro * FASCIA_MAX)
  // con meno di due intervalli in accordo non c'è un tempo: un tocco solo non basta a dirlo
  if (buoni.length < 2) return null
  return 60000 / (buoni.reduce((a, b) => a + b, 0) / buoni.length)
}

export type MisuraTap = { tocchi: number; bpm: number | null }

/** Quanti tocchi ci sono e, se bastano, il BPM al decimo. */
export function misuraTap(tocchi: number[]): MisuraTap {
  const bpm = bpmDaTocchi(tocchi)
  return { tocchi: tocchi.length, bpm: bpm === null ? null : Math.round(bpm * 10) / 10 }
}
