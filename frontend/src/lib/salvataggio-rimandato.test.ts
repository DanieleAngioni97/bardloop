import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { creaRimandato } from './salvataggio-rimandato'

type Valori = { tema: string; decorazioni: boolean; colori: string }

beforeEach(() => {
  vi.useFakeTimers()
})
afterEach(() => {
  vi.useRealTimers()
})

describe('creaRimandato', () => {
  it('manda i cambi uniti dopo la pausa, riavviata a ogni cambio', () => {
    const esegui = vi.fn()
    const r = creaRimandato<Valori>(500)

    r.programma({ tema: 'personale', colori: 'a' }, esegui)
    vi.advanceTimersByTime(400)
    r.programma({ colori: 'b' }, esegui)
    vi.advanceTimersByTime(400)
    expect(esegui).not.toHaveBeenCalled()
    vi.advanceTimersByTime(100)

    expect(esegui).toHaveBeenCalledOnce()
    expect(esegui).toHaveBeenCalledWith({ tema: 'personale', colori: 'b' })
  })

  it('scegliere un altro tema entro la pausa: il rimandato non parte più e il tema nuovo vince', () => {
    const esegui = vi.fn()
    const r = creaRimandato<Valori>(500)
    r.programma({ tema: 'personale', colori: 'a' }, esegui)

    const unito = r.unisci({ tema: 'neon' })
    vi.advanceTimersByTime(5000)

    expect(unito).toEqual({ tema: 'neon', colori: 'a' })
    expect(esegui).not.toHaveBeenCalled()
  })

  it("senza nulla in attesa unisci restituisce il cambio così com'è", () => {
    const r = creaRimandato<Valori>(500)
    expect(r.unisci({ decorazioni: false })).toEqual({ decorazioni: false })
  })

  it('dopo unisci l\'attesa è vuota: un nuovo programma riparte da zero', () => {
    const esegui = vi.fn()
    const r = creaRimandato<Valori>(500)
    r.programma({ colori: 'a' }, esegui)
    r.unisci({ tema: 'neon' })
    r.programma({ decorazioni: false }, esegui)
    vi.advanceTimersByTime(500)
    expect(esegui).toHaveBeenCalledOnce()
    expect(esegui).toHaveBeenCalledWith({ decorazioni: false })
  })

  it('svuota manda subito quello che aspetta, una volta sola', () => {
    const esegui = vi.fn()
    const r = creaRimandato<Valori>(500)
    r.programma({ colori: 'a' }, esegui)
    r.svuota()
    r.svuota()
    vi.advanceTimersByTime(1000)
    expect(esegui).toHaveBeenCalledOnce()
    expect(esegui).toHaveBeenCalledWith({ colori: 'a' })
  })
})
