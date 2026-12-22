// @vitest-environment jsdom
// preferenze.ts legge `localStorage` al caricamento: Node 25 e successivi lo hanno globale,
// Node 24 (quello della CI) no
import { describe, expect, it, vi } from 'vitest'
import { creaPreferenze } from './preferenze'

const memoria = () => {
  const dati = new Map<string, string>()
  return {
    getItem: (k: string) => dati.get(k) ?? null,
    setItem: (k: string, v: string) => void dati.set(k, v),
  }
}

describe('preferenze', () => {
  it("all'avvio quelle del server vincono su quelle rimaste nel browser", async () => {
    const archivio = memoria()
    archivio.setItem('lettore.altezzaOnda', '200')
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ 'lettore.altezzaOnda': '80' })))
    const p = creaPreferenze(archivio, fetch)
    await p.carica()
    expect(p.leggi('lettore.altezzaOnda')).toBe('80')
  })

  it('senza server si tiene quello che c’è nel browser', async () => {
    const archivio = memoria()
    archivio.setItem('lettore.formatoTempo', 'battute')
    const p = creaPreferenze(archivio, vi.fn().mockRejectedValue(new Error('offline')))
    await p.carica()
    expect(p.leggi('lettore.formatoTempo')).toBe('battute')
  })

  it('scrivere aggiorna subito il browser e manda al server solo l’ultimo valore di una raffica', async () => {
    vi.useFakeTimers()
    const fetch = vi.fn().mockResolvedValue(new Response('{}'))
    const p = creaPreferenze(memoria(), fetch)
    for (const h of ['100', '90', '80']) p.scrivi('lettore.altezzaOnda', h)
    expect(p.leggi('lettore.altezzaOnda')).toBe('80')
    expect(fetch).not.toHaveBeenCalled()
    await vi.runAllTimersAsync()
    expect(fetch).toHaveBeenCalledTimes(1)
    const [url, init] = fetch.mock.calls[0]
    expect(url).toBe('/api/preferenze/lettore.altezzaOnda')
    expect(init).toMatchObject({ method: 'PUT', body: JSON.stringify({ valore: '80' }) })
    vi.useRealTimers()
  })

  it('chiudendo la pagina subito dopo una scrittura, il valore parte lo stesso e sopravvive alla chiusura', () => {
    vi.useFakeTimers()
    const fetch = vi.fn().mockResolvedValue(new Response('{}'))
    const p = creaPreferenze(memoria(), fetch)
    p.scrivi('lettore.ordinamentoElenchi', '{"brani":"durata"}')
    p.svuota()
    expect(fetch).toHaveBeenCalledTimes(1)
    const [url, init] = fetch.mock.calls[0]
    expect(url).toBe('/api/preferenze/lettore.ordinamentoElenchi')
    expect(init).toMatchObject({ method: 'PUT', keepalive: true, body: JSON.stringify({ valore: '{"brani":"durata"}' }) })
    vi.runAllTimers()
    expect(fetch).toHaveBeenCalledTimes(1)
    vi.useRealTimers()
  })

  it('senza scritture in attesa, chiudere la pagina non manda niente', () => {
    const fetch = vi.fn()
    creaPreferenze(memoria(), fetch).svuota()
    expect(fetch).not.toHaveBeenCalled()
  })
})
