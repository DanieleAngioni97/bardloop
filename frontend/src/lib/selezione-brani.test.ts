import { describe, expect, it } from 'vitest'
import { dopoClic, NESSUNA, type Selezione } from './selezione-brani'

const nessuno = { mod: false, maiusc: false }
const mod = { mod: true, maiusc: false }
const maiusc = { mod: false, maiusc: true }
const entrambi = { mod: true, maiusc: true }

const sel = (indici: number[], ancora: number | null = indici[indici.length - 1] ?? null): Selezione => ({
  indici,
  ancora,
})

describe('clic su una riga', () => {
  it('seleziona solo quella e la fa ancora', () => {
    expect(dopoClic(NESSUNA, 2, nessuno)).toEqual(sel([2], 2))
    expect(dopoClic(sel([0, 1, 4]), 3, nessuno)).toEqual(sel([3], 3))
  })

  it('su una riga già selezionata in un gruppo lascia solo quella', () => {
    expect(dopoClic(sel([1, 2, 3]), 2, nessuno)).toEqual(sel([2], 2))
  })
})

describe('Cmd o Ctrl più clic', () => {
  it('aggiunge la riga, tenendo l’ordine dell’elenco, e la fa ancora', () => {
    expect(dopoClic(sel([4], 4), 1, mod)).toEqual(sel([1, 4], 1))
  })

  it('toglie la riga se c’era già', () => {
    expect(dopoClic(sel([1, 4], 4), 4, mod)).toEqual(sel([1], 4))
    expect(dopoClic(sel([2], 2), 2, mod).indici).toEqual([])
  })
})

describe('Maiusc più clic', () => {
  it('seleziona dall’ancora alla riga cliccata, in avanti e indietro', () => {
    expect(dopoClic(sel([1], 1), 4, maiusc)).toEqual(sel([1, 2, 3, 4], 1))
    expect(dopoClic(sel([4], 4), 1, maiusc)).toEqual(sel([1, 2, 3, 4], 4))
  })

  it('un secondo Maiusc+clic riparte dalla stessa ancora e sostituisce l’intervallo di prima', () => {
    const primo = dopoClic(sel([1], 1), 5, maiusc)
    expect(dopoClic(primo, 3, maiusc)).toEqual(sel([1, 2, 3], 1))
  })

  it('senza ancora l’intervallo parte dalla riga stessa', () => {
    expect(dopoClic(NESSUNA, 3, maiusc)).toEqual(sel([3], 3))
  })

  it('con anche Cmd o Ctrl l’intervallo si aggiunge a ciò che c’è', () => {
    expect(dopoClic(sel([0, 4], 4), 6, entrambi)).toEqual(sel([0, 4, 5, 6], 4))
  })
})
