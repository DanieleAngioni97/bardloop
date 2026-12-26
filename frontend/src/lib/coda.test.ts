import { describe, expect, it } from 'vitest'
import type { VoceCoda } from '../api'
import { vociFisse, sezioniCoda } from './coda'

const voce = (id: string): VoceCoda => ({ id, titolo: id.toUpperCase(), artista: 'Artista', durata_s: 100 })
const CODA = ['a', 'b', 'c', 'd'].map(voce)

describe('sezioniCoda', () => {
  it('divide la coda in suonati, brano che suona e prossimi, con la posizione di ognuno nella coda', () => {
    const s = sezioniCoda(CODA, 1)
    expect(s.suonati).toEqual([{ voce: CODA[0], indice: 0 }])
    expect(s.corrente).toEqual({ voce: CODA[1], indice: 1 })
    expect(s.prossimi).toEqual([
      { voce: CODA[2], indice: 2 },
      { voce: CODA[3], indice: 3 },
    ])
  })

  it("il primo brano che suona non ha suonati; l'ultimo non ha prossimi", () => {
    expect(sezioniCoda(CODA, 0).suonati).toEqual([])
    expect(sezioniCoda(CODA, 3).prossimi).toEqual([])
  })

  it('senza un brano in corso tutta la coda è «prossimi»', () => {
    const s = sezioniCoda(CODA, -1)
    expect(s.corrente).toBeNull()
    expect(s.suonati).toEqual([])
    expect(s.prossimi.map((p) => p.indice)).toEqual([0, 1, 2, 3])
  })

  it('una coda vuota non ha niente', () => {
    expect(sezioniCoda([], -1)).toEqual({ suonati: [], corrente: null, prossimi: [] })
  })

  it('un indice oltre la coda non inventa un brano che suona', () => {
    expect(sezioniCoda(CODA, 9).corrente).toBeNull()
  })
})

describe('vociFisse', () => {
  const prossimi = sezioniCoda(CODA, 1).prossimi

  it('di norma tutti i prossimi si muovono', () => {
    expect(vociFisse(prossimi, null)).toBe(0)
  })

  it('il brano che sta arrivando (passaggio iniziato) resta dov’è', () => {
    expect(vociFisse(prossimi, { brano: 'c', sezione: null, caricato: false, titolo: 'c', nome_sezione: null, al_secondo: null })).toBe(1)
  })

  it('un passaggio verso un brano non in testa ai prossimi non ferma niente', () => {
    expect(vociFisse(prossimi, { brano: 'd', sezione: null, caricato: false, titolo: 'd', nome_sezione: null, al_secondo: null })).toBe(0)
  })
})
