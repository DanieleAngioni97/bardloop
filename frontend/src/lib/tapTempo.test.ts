import { describe, expect, it } from 'vitest'
import { aggiungiTocco, bpmDaTocchi, PAUSA_AZZERA_MS, TOCCHI_MINIMI } from './tapTempo'

/** Un generatore pseudocasuale con seme, perché i test con rumore siano ripetibili. */
function casuale(seme: number) {
  let s = seme
  return () => {
    s = (s + 0x6d2b79f5) | 0
    let t = Math.imul(s ^ (s >>> 15), 1 | s)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** I tempi (ms) di `n` tocchi a `bpm`, ciascuno spostato a caso di ±`jitterMs`, come una persona che batte. */
function tocchi(bpm: number, n: number, jitterMs: number, seme = 1, inizio = 1000): number[] {
  const rnd = casuale(seme)
  const passo = 60000 / bpm
  return Array.from({ length: n }, (_, i) => Math.round(inizio + i * passo + (rnd() * 2 - 1) * jitterMs))
}

describe('bpmDaTocchi', () => {
  it("serve almeno TOCCHI_MINIMI tocchi: prima non c'è un BPM", () => {
    expect(TOCCHI_MINIMI).toBe(4)
    const t = tocchi(100, 8, 0)
    expect(bpmDaTocchi([])).toBeNull()
    expect(bpmDaTocchi(t.slice(0, 1))).toBeNull()
    expect(bpmDaTocchi(t.slice(0, 3))).toBeNull()
    expect(bpmDaTocchi(t.slice(0, 4))).toBeCloseTo(100, 1)
  })

  it('tocchi esatti: il BPM è quello vero, lenti e veloci', () => {
    for (const bpm of [40, 55, 60, 65, 70, 90, 120, 140, 180, 220]) {
      expect(bpmDaTocchi(tocchi(bpm, 8, 0)), `${bpm} BPM`).toBeCloseTo(bpm, 1)
    }
  })

  it('tocchi umani (±25 ms): resta entro 2 BPM nei tempi lenti', () => {
    for (const bpm of [55, 58, 62, 66, 70]) {
      for (const seme of [1, 2, 3, 4, 5]) {
        const letto = bpmDaTocchi(tocchi(bpm, 8, 25, seme))
        expect(Math.abs((letto ?? 0) - bpm), `${bpm} BPM, seme ${seme}`).toBeLessThan(2)
      }
    }
  })

  it("tocchi umani nei tempi veloci: l'errore relativo resta sotto il 3%", () => {
    for (const bpm of [120, 140, 160, 180]) {
      for (const seme of [1, 2, 3, 4, 5]) {
        const letto = bpmDaTocchi(tocchi(bpm, 10, 20, seme))
        expect(Math.abs((letto ?? 0) - bpm) / bpm, `${bpm} BPM, seme ${seme}`).toBeLessThan(0.03)
      }
    }
  })

  it('un tocco saltato (intervallo doppio) non dimezza il BPM', () => {
    const t = tocchi(64, 10, 15)
    const saltato = t.filter((_, i) => i !== 5)
    const letto = bpmDaTocchi(saltato)!
    expect(Math.abs(letto - 64)).toBeLessThan(2)
  })

  it('un tocco doppio per sbaglio (due intervalli corti) non raddoppia il BPM', () => {
    const t = tocchi(64, 10, 15)
    const doppio = [...t.slice(0, 5), t[4] + 90, ...t.slice(5)]
    const letto = bpmDaTocchi(doppio)!
    expect(Math.abs(letto - 64)).toBeLessThan(2)
  })

  it('un primo tocco lontano dagli altri (fuori scala) viene scartato', () => {
    const t = tocchi(70, 8, 10, 3, 5000)
    const letto = bpmDaTocchi([t[0] - 1300, ...t])!
    expect(Math.abs(letto - 70)).toBeLessThan(1.5)
  })

  it('con intervalli tutti diversi non dà un BPM', () => {
    // 4 tocchi con intervalli 300, 900, 1500: nessuno è «il tempo»
    expect(bpmDaTocchi([0, 300, 1200, 2700])).toBeNull()
  })
})

describe('aggiungiTocco', () => {
  it('accumula i tocchi', () => {
    expect(aggiungiTocco([], 1000)).toEqual([1000])
    expect(aggiungiTocco([1000], 1500)).toEqual([1000, 1500])
  })

  it('dopo una pausa lunga ricomincia da capo', () => {
    expect(PAUSA_AZZERA_MS).toBe(2000)
    expect(aggiungiTocco([1000, 1500, 2000], 2000 + PAUSA_AZZERA_MS)).toEqual([1000, 1500, 2000, 4000])
    expect(aggiungiTocco([1000, 1500, 2000], 2000 + PAUSA_AZZERA_MS + 1)).toEqual([4001])
  })

  it('non cresce senza fine: tiene gli ultimi tocchi', () => {
    let t: number[] = []
    for (let i = 0; i < 100; i++) t = aggiungiTocco(t, 1000 + i * 500)
    expect(t.length).toBeLessThanOrEqual(16)
    expect(t[t.length - 1]).toBe(1000 + 99 * 500)
  })
})
