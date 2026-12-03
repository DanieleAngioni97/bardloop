import { describe, expect, it } from 'vitest'
import { altezzaOnda, scorrimentoPerSeguire, zoomPossibili } from './vista'

describe('scorrimentoPerSeguire', () => {
  it('non muove la vista se la testina è già visibile', () => {
    expect(scorrimentoPerSeguire(500, 0, 1000)).toBeNull()
  })

  it('quando la testina esce a destra, gira pagina e la porta vicino al bordo sinistro', () => {
    expect(scorrimentoPerSeguire(1200, 0, 1000)).toBe(1100)
  })

  it('quando la testina è a sinistra della vista (per esempio dopo un salto indietro), ci va', () => {
    expect(scorrimentoPerSeguire(300, 2000, 1000)).toBe(200)
  })

  it('non scorre prima dell\'inizio', () => {
    expect(scorrimentoPerSeguire(50, 900, 1000)).toBe(0)
  })
})

describe('zoomPossibili', () => {
  it('tiene solo gli zoom che il browser riesce a disegnare per tutta la durata', () => {
    expect(zoomPossibili(305, [2, 5, 10, 20, 40, 80], 2)).toEqual([2, 5, 10, 20, 40])
    expect(zoomPossibili(100, [2, 5, 10, 20, 40, 80], 2)).toEqual([2, 5, 10, 20, 40, 80])
  })

  it('lascia sempre almeno lo zoom più piccolo', () => {
    expect(zoomPossibili(100_000, [2, 5], 2)).toEqual([2])
  })
})

describe('altezzaOnda', () => {
  it('senza valore salvato parte più bassa di prima (120 px)', () => {
    expect(altezzaOnda(null)).toBe(120)
  })

  it('usa il valore salvato, arrotondato', () => {
    expect(altezzaOnda('200.4')).toBe(200)
  })

  it('resta tra 60 e 400 px, anche con valori rovinati', () => {
    expect(altezzaOnda('10')).toBe(60)
    expect(altezzaOnda('9999')).toBe(400)
    expect(altezzaOnda('abc')).toBe(120)
  })
})
