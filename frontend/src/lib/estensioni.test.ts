import { afterEach, describe, expect, it } from 'vitest'
import { estensioni, estensioniDisponibili, registraEstensione, vociMenuExtra, type ContestoVoceExtra } from './estensioni'

const contesto: ContestoVoceExtra = {
  branoId: 'a',
  t: 3,
  tratto: null,
  sezione: null,
  apriPannello: () => {},
}

const toglie: Array<() => void> = []
const registra = (...args: Parameters<typeof registraEstensione>) => {
  const toglila = registraEstensione(...args)
  toglie.push(toglila)
  return toglila
}

afterEach(() => {
  while (toglie.length) toglie.pop()!()
})

describe('estensioni', () => {
  it('senza estensioni: nessuna voce in più', () => {
    expect(estensioni()).toHaveLength(0)
    expect(vociMenuExtra(contesto)).toEqual([])
  })

  it('le voci di ogni estensione arrivano con il contesto, nell\'ordine di registrazione', () => {
    registra({ id: 'x', vociMenu: (c) => [{ id: 'x1', etichetta: `x a ${c.t}`, esegui: () => {} }] })
    registra({ id: 'y', vociMenu: () => [{ id: 'y1', etichetta: 'y', esegui: () => {} }] })
    registra({ id: 'z' })
    expect(vociMenuExtra(contesto).map((v) => v.etichetta)).toEqual(['x a 3', 'y'])
  })

  it('con lo stesso id la seconda registrazione sostituisce la prima', () => {
    registra({ id: 'x', vociMenu: () => [{ id: 'v1', etichetta: 'vecchia', esegui: () => {} }] })
    registra({ id: 'x', vociMenu: () => [{ id: 'v2', etichetta: 'nuova', esegui: () => {} }] })
    expect(estensioni()).toHaveLength(1)
    expect(vociMenuExtra(contesto).map((v) => v.etichetta)).toEqual(['nuova'])
  })

  it('la funzione restituita toglie l\'estensione', () => {
    const toglila = registra({ id: 'x', vociMenu: () => [{ id: 'v', etichetta: 'v', esegui: () => {} }] })
    toglila()
    expect(estensioni()).toHaveLength(0)
    expect(vociMenuExtra(contesto)).toEqual([])
  })

  it("un'estensione non disponibile non ha voci e non è tra le disponibili", () => {
    let c = false
    registra({ id: 'x', disponibile: () => c, vociMenu: () => [{ id: 'v', etichetta: 'v', esegui: () => {} }] })
    registra({ id: 'y' })
    expect(vociMenuExtra(contesto)).toEqual([])
    expect(estensioniDisponibili().map((e) => e.id)).toEqual(['y'])
    c = true
    expect(vociMenuExtra(contesto).map((v) => v.id)).toEqual(['v'])
    expect(estensioniDisponibili().map((e) => e.id)).toEqual(['x', 'y'])
  })

  it('toglierne una già sostituita non toglie la nuova', () => {
    const vecchia = registra({ id: 'x' })
    registra({ id: 'x', vociMenu: () => [{ id: 'v', etichetta: 'v', esegui: () => {} }] })
    vecchia()
    expect(vociMenuExtra(contesto)).toHaveLength(1)
  })
})
