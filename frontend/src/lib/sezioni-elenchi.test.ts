import { describe, expect, it, vi } from 'vitest'
import { ancoraVisibile, CHIAVE_SEZIONI, creaSezioniElenchi, scorrimentoPerAncora } from './sezioni-elenchi'

const archivio = (iniziale: Record<string, string> = {}) => {
  const dati = new Map(Object.entries(iniziale))
  return {
    leggi: (k: string) => dati.get(k) ?? null,
    scrivi: vi.fn((k: string, v: string) => void dati.set(k, v)),
  }
}

describe('ancora di scorrimento', () => {
  // tre righe da 50 px, la cima dell'area che scorre è a 100
  const righe = [
    { top: 60, bottom: 110 },
    { top: 110, bottom: 160 },
    { top: 160, bottom: 210 },
  ]

  it('la prima riga visibile è la prima che finisce sotto la cima, anche se è tagliata', () => {
    expect(ancoraVisibile(righe, 100)).toEqual({ indice: 0, distanza: -40 })
    expect(ancoraVisibile(righe, 110)).toEqual({ indice: 1, distanza: 0 })
  })

  it('senza righe sotto la cima non c\'è ancora', () => {
    expect(ancoraVisibile(righe, 300)).toBeNull()
    expect(ancoraVisibile([], 0)).toBeNull()
  })

  it("dopo il cambio si scorre della differenza, così la riga resta dov'era", () => {
    const ancora = { indice: 1, distanza: 10 }
    // la riga è salita di 35 px: si scorre indietro di 35 (negativo)
    expect(scorrimentoPerAncora(ancora, 75, 100)).toBe(-35)
    // la riga è scesa di 20: si scorre in avanti di 20
    expect(scorrimentoPerAncora(ancora, 130, 100)).toBe(20)
    expect(scorrimentoPerAncora(ancora, 110, 100)).toBe(0)
  })
})

describe('sezioni degli elenchi', () => {
  it('la chiave delle preferenze è sezioni-elenchi', () => {
    expect(CHIAVE_SEZIONI).toBe('sezioni-elenchi')
  })

  it('senza preferenza le sezioni sono visibili', () => {
    expect(creaSezioniElenchi(archivio()).visibili()).toBe(true)
  })

  it('la preferenza salvata vale: «no» le nasconde, «si» le mostra', () => {
    expect(creaSezioniElenchi(archivio({ [CHIAVE_SEZIONI]: 'no' })).visibili()).toBe(false)
    expect(creaSezioniElenchi(archivio({ [CHIAVE_SEZIONI]: 'si' })).visibili()).toBe(true)
  })

  it('un valore che non si capisce lascia le sezioni visibili', () => {
    expect(creaSezioniElenchi(archivio({ [CHIAVE_SEZIONI]: 'boh' })).visibili()).toBe(true)
  })

  it('alterna passa da visibili a nascoste e ritorno, e salva la scelta', () => {
    const a = archivio()
    const s = creaSezioniElenchi(a)
    s.alterna()
    expect(s.visibili()).toBe(false)
    expect(a.scrivi).toHaveBeenLastCalledWith(CHIAVE_SEZIONI, 'no')
    s.alterna()
    expect(s.visibili()).toBe(true)
    expect(a.scrivi).toHaveBeenLastCalledWith(CHIAVE_SEZIONI, 'si')
  })

  it('chi si è iscritto viene avvisato a ogni cambio, e non più dopo aver smesso', () => {
    const s = creaSezioniElenchi(archivio())
    const ascolta = vi.fn()
    const smetti = s.iscriviti(ascolta)
    s.alterna()
    s.imposta(true)
    expect(ascolta).toHaveBeenCalledTimes(2)
    smetti()
    s.alterna()
    expect(ascolta).toHaveBeenCalledTimes(2)
  })

  it("impostare lo stato che c'è già non avvisa nessuno", () => {
    const s = creaSezioniElenchi(archivio())
    const ascolta = vi.fn()
    s.iscriviti(ascolta)
    s.imposta(true)
    expect(ascolta).not.toHaveBeenCalled()
  })

  it('prima del cambio chi lo chiede è avvisato con il valore ancora vecchio', () => {
    const s = creaSezioniElenchi(archivio())
    const visto: boolean[] = []
    s.primaDelCambio(() => visto.push(s.visibili()))
    s.alterna()
    expect(visto).toEqual([true])
  })
})
