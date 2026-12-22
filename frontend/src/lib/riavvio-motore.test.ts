// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ascoltaRitorno, creaRiavvioAutomatico } from './riavvio-motore'

const assesta = () => new Promise((fine) => setTimeout(fine, 0))

function nuovo(riavvia = vi.fn(() => Promise.resolve())) {
  return { riavvia, auto: creaRiavvioAutomatico(riavvia) }
}

describe('riavvio automatico del motore', () => {
  it('con il motore in errore, al ritorno nella finestra riavvia una volta', () => {
    const { riavvia, auto } = nuovo()
    auto.imposta('errore')
    auto.alRitorno()
    expect(riavvia).toHaveBeenCalledTimes(1)
    expect(auto.provato()).toBe(true)
  })

  it('con il motore attivo non fa niente', () => {
    const { riavvia, auto } = nuovo()
    auto.imposta('attivo')
    auto.alRitorno()
    expect(riavvia).not.toHaveBeenCalled()
    expect(auto.provato()).toBe(false)
  })

  it('con un errore che persiste, i ritorni successivi non riavviano', async () => {
    const { riavvia, auto } = nuovo()
    auto.imposta('errore')
    auto.alRitorno()
    await assesta()
    auto.alRitorno()
    auto.alRitorno()
    expect(riavvia).toHaveBeenCalledTimes(1)
  })

  it('anche se il tentativo fallisce, non ne fa un altro per lo stesso errore', async () => {
    const riavvia = vi.fn(() => Promise.reject(new Error('Pd non parte')))
    const { auto } = nuovo(riavvia)
    auto.imposta('errore')
    auto.alRitorno()
    await assesta()
    await assesta()
    auto.alRitorno()
    expect(riavvia).toHaveBeenCalledTimes(1)
  })

  it('il passaggio dello stato per «avvio» causato dal tentativo non lo riarma', () => {
    const { riavvia, auto } = nuovo()
    auto.imposta('errore')
    auto.alRitorno()
    auto.imposta('avvio')
    auto.imposta('errore')
    auto.alRitorno()
    expect(riavvia).toHaveBeenCalledTimes(1)
  })

  it('se il motore torna attivo e poi va di nuovo in errore, riprova', async () => {
    const { riavvia, auto } = nuovo()
    auto.imposta('errore')
    auto.alRitorno()
    await assesta()
    await assesta()
    auto.imposta('attivo')
    expect(auto.provato()).toBe(false)
    auto.imposta('errore')
    auto.alRitorno()
    expect(riavvia).toHaveBeenCalledTimes(2)
  })

  it('con un riavvio già in corso (stato «avvio») non ne lancia un altro', () => {
    const { riavvia, auto } = nuovo()
    auto.imposta('avvio')
    auto.alRitorno()
    expect(riavvia).not.toHaveBeenCalled()
  })

  it('con una richiesta di riavvio ancora in volo non ne lancia un altro', () => {
    const { riavvia, auto } = nuovo(vi.fn(() => new Promise<void>(() => {})))
    auto.imposta('errore')
    auto.alRitorno()
    auto.imposta('attivo')
    auto.imposta('errore')
    auto.alRitorno()
    expect(riavvia).toHaveBeenCalledTimes(1)
  })
})

describe('ascolto del ritorno nella finestra', () => {
  afterEach(() => vi.restoreAllMocks())

  it('reagisce al focus della finestra e alla pagina che torna visibile, non a quella nascosta', () => {
    const alRitorno = vi.fn()
    const ferma = ascoltaRitorno(window, document, alRitorno)
    window.dispatchEvent(new Event('focus'))
    expect(alRitorno).toHaveBeenCalledTimes(1)
    const visibilita = vi.spyOn(document, 'visibilityState', 'get')
    visibilita.mockReturnValue('hidden')
    document.dispatchEvent(new Event('visibilitychange'))
    expect(alRitorno).toHaveBeenCalledTimes(1)
    visibilita.mockReturnValue('visible')
    document.dispatchEvent(new Event('visibilitychange'))
    expect(alRitorno).toHaveBeenCalledTimes(2)
    ferma()
    window.dispatchEvent(new Event('focus'))
    expect(alRitorno).toHaveBeenCalledTimes(2)
  })
})
