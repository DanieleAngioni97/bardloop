import { describe, expect, it, vi } from 'vitest'
import { chiudiConEsc, pannelloAperto, registraChiusuraEsc } from './chiusuraEsc'

describe('chiusura con Esc', () => {
  it('senza pannelli aperti non chiude nulla: Esc resta ai gestori normali', () => {
    expect(chiudiConEsc()).toBe(false)
  })

  it('chiude il pannello aperto e lo dice, così Esc non sfuma anche i suoni', () => {
    const chiudi = vi.fn()
    const toglie = registraChiusuraEsc(chiudi)
    expect(chiudiConEsc()).toBe(true)
    expect(chiudi).toHaveBeenCalledTimes(1)
    toglie()
  })

  it('con due pannelli sovrapposti chiude solo quello in cima', () => {
    const sotto = vi.fn()
    const sopra = vi.fn()
    const togliSotto = registraChiusuraEsc(sotto)
    const togliSopra = registraChiusuraEsc(sopra)
    chiudiConEsc()
    expect(sopra).toHaveBeenCalledTimes(1)
    expect(sotto).not.toHaveBeenCalled()
    togliSopra()
    chiudiConEsc()
    expect(sotto).toHaveBeenCalledTimes(1)
    togliSotto()
  })

  it('un pannello già chiuso non si richiude e Esc torna libero', () => {
    const chiudi = vi.fn()
    registraChiusuraEsc(chiudi)()
    expect(chiudiConEsc()).toBe(false)
    expect(chiudi).not.toHaveBeenCalled()
  })

  it('dice se un pannello è aperto, finché non si chiude', () => {
    expect(pannelloAperto()).toBe(false)
    const toglie = registraChiusuraEsc(() => {})
    expect(pannelloAperto()).toBe(true)
    toglie()
    expect(pannelloAperto()).toBe(false)
  })

  it('una chiusura senza blocco prende Esc ma non ferma i tasti dei riquadri', () => {
    const chiudi = vi.fn()
    const toglie = registraChiusuraEsc(chiudi, { bloccaTasti: false })
    expect(pannelloAperto()).toBe(false)
    expect(chiudiConEsc()).toBe(true)
    expect(chiudi).toHaveBeenCalledTimes(1)
    toglie()
  })

  it('con un pannello e una chiusura senza blocco i tasti restano fermi finché c\'è il pannello', () => {
    const togliPannello = registraChiusuraEsc(() => {})
    const togliModifica = registraChiusuraEsc(() => {}, { bloccaTasti: false })
    expect(pannelloAperto()).toBe(true)
    togliPannello()
    expect(pannelloAperto()).toBe(false)
    togliModifica()
  })
})
