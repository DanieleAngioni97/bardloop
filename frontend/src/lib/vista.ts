/** Larghezza massima, in pixel reali, che un canvas del browser disegna senza sparire. */
const PIXEL_MASSIMI = 32000

/** Gli zoom (pixel al secondo) con cui la forma d'onda dell'intero brano si disegna ancora. */
export function zoomPossibili(durata: number, livelli: number[], dpr: number): number[] {
  const validi = livelli.filter((z) => durata * z * dpr <= PIXEL_MASSIMI)
  return validi.length ? validi : livelli.slice(0, 1)
}

/**
 * Come Reaper durante la riproduzione: se la testina esce dalla vista, la vista gira pagina
 * e la riporta vicino al bordo sinistro. Restituisce il nuovo scorrimento, o null se va bene così.
 */
export function scorrimentoPerSeguire(x: number, scorrimento: number, larghezza: number): number | null {
  if (x >= scorrimento && x <= scorrimento + larghezza * 0.95) return null
  return Math.max(0, x - larghezza * 0.1)
}

export const ALTEZZA_ONDA = { minima: 60, massima: 400, iniziale: 120 }

/** L'altezza della forma d'onda dal valore salvato, dentro i limiti; senza valore, quella iniziale. */
export function altezzaOnda(salvata: string | null): number {
  const n = Number(salvata)
  if (salvata === null || !Number.isFinite(n)) return ALTEZZA_ONDA.iniziale
  return Math.round(Math.min(ALTEZZA_ONDA.massima, Math.max(ALTEZZA_ONDA.minima, n)))
}
