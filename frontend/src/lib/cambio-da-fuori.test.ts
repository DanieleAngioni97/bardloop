import { describe, expect, it } from 'vitest'
import { accogliDaFuori, ETICHETTA_DA_FUORI, uguali } from './cambio-da-fuori'
import { annulla, corrente, fai, inizia, puoAnnullare, ripeti } from './cronologia'

type S = { bpm: number; nome: string }
const A: S = { bpm: 100, nome: 'A' }

describe('cambio della scheda da fuori', () => {
  it('senza modifiche non salvate la scheda nuova è una voce, e annulla torna alla vecchia', () => {
    const fuori: S = { ...A, bpm: 120 }
    const r = accogliDaFuori(inizia(A), A, fuori)
    expect(r).not.toBeNull()
    expect(corrente(r!)).toEqual(fuori)
    expect(r!.voci.at(-1)!.etichetta).toBe(ETICHETTA_DA_FUORI)
    expect(corrente(annulla(r!))).toEqual(A)
  })

  it('con modifiche non salvate annulla riporta alla bozza di prima, non alla scheda salvata', () => {
    const bozza: S = { ...A, nome: 'bozza non salvata' }
    const c = fai(inizia(A), bozza, 'Rinominata')
    const fuori: S = { ...A, bpm: 120 }
    const r = accogliDaFuori(c, A, fuori)!
    expect(corrente(r)).toEqual(fuori)
    const indietro = annulla(r)
    expect(corrente(indietro)).toEqual(bozza)
    expect(corrente(annulla(indietro))).toEqual(A)
    expect(corrente(ripeti(indietro))).toEqual(fuori)
  })

  it('la scheda uguale a quella che l\'editor già conosce non aggiunge niente (il proprio salvataggio)', () => {
    const c = fai(inizia(A), { ...A, bpm: 90 }, 'Tempo')
    expect(accogliDaFuori(c, A, { ...A })).toBeNull()
  })

  it('se la bozza è già uguale a quella di fuori, la cronologia non cambia', () => {
    const fuori: S = { ...A, bpm: 120 }
    const c = fai(inizia(A), { ...fuori }, 'Tempo')
    const r = accogliDaFuori(c, A, fuori)!
    expect(r).toBe(c)
    expect(puoAnnullare(r)).toBe(true)
  })

  it('uguali confronta per contenuto, non per identità', () => {
    expect(uguali({ ...A }, { ...A })).toBe(true)
    expect(uguali(A, { ...A, bpm: 101 })).toBe(false)
  })
})
