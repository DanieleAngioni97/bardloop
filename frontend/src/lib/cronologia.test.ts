import { describe, expect, it } from 'vitest'
import { annulla, corrente, fai, inizia, LIMITE_VOCI, puoAnnullare, puoRipetere, ripeti, vaiA } from './cronologia'

describe('cronologia della bozza', () => {
  it('annulla e ripeti tornano agli stati di prima e di dopo', () => {
    let c = inizia(0)
    c = fai(c, 1, 'uno')
    c = fai(c, 2, 'due')
    c = annulla(c)
    expect(corrente(c)).toBe(1)
    c = annulla(c)
    expect(corrente(c)).toBe(0)
    expect(puoAnnullare(c)).toBe(false)
    c = ripeti(c)
    expect(corrente(c)).toBe(1)
    expect(puoRipetere(c)).toBe(true)
  })

  it('annulla e ripeti ai bordi non cambiano niente', () => {
    const c = inizia(0)
    expect(annulla(c)).toBe(c)
    expect(ripeti(c)).toBe(c)
  })

  it('una modifica dopo un annulla perde il ripeti', () => {
    let c = fai(fai(inizia(0), 1, 'uno'), 2, 'due')
    c = fai(annulla(c), 3, 'tre')
    expect(puoRipetere(c)).toBe(false)
    expect(c.voci.map((v) => v.stato)).toEqual([0, 1, 3])
  })

  it('uno stesso stato non aggiunge una voce', () => {
    const c = fai(inizia(0), 1, 'uno')
    expect(fai(c, corrente(c), 'di nuovo')).toBe(c)
  })

  it('un gesto continuo diventa una voce sola', () => {
    let c = inizia(0)
    for (const t of [1, 2, 3]) c = fai(c, t, 'Spostato B', 'trascina-1')
    expect(c.voci.map((v) => v.stato)).toEqual([0, 3])
    c = fai(c, 4, 'Spostato B', 'trascina-2')
    expect(c.voci.map((v) => v.stato)).toEqual([0, 3, 4])
  })

  it('dopo un annulla lo stesso gesto non si fonde con la voce tornata corrente', () => {
    let c = fai(fai(inizia(0), 1, 'bpm', 'campo-bpm'), 2, 'altro')
    c = annulla(c)
    c = fai(c, 5, 'bpm', 'campo-bpm')
    expect(c.voci.map((v) => v.stato)).toEqual([0, 1, 5])
  })

  it('vaiA torna a una voce del registro e tiene le altre per il ripeti', () => {
    let c = fai(fai(fai(inizia(0), 1, 'a'), 2, 'b'), 3, 'c')
    c = vaiA(c, 1)
    expect(corrente(c)).toBe(1)
    expect(ripeti(c).indice).toBe(2)
    expect(vaiA(c, 99)).toBe(c)
  })

  it(`tiene al massimo ${LIMITE_VOCI} voci, perdendo le più vecchie`, () => {
    let c = inizia(0)
    for (let i = 1; i <= LIMITE_VOCI + 10; i++) c = fai(c, i, `passo ${i}`)
    expect(c.voci).toHaveLength(LIMITE_VOCI)
    expect(corrente(c)).toBe(LIMITE_VOCI + 10)
    expect(c.voci[0].stato).toBe(11)
  })
})
