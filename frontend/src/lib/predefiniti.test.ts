import { describe, expect, it, vi } from 'vitest'
import { creaPredefiniti, PREDEFINITI_DI_FABBRICA, type Predefiniti } from './predefiniti'

const risposta = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status })

describe('predefiniti', () => {
  it('prima di caricarli valgono quelli di fabbrica', () => {
    expect(creaPredefiniti(vi.fn()).valori()).toEqual(PREDEFINITI_DI_FABBRICA)
    expect(PREDEFINITI_DI_FABBRICA).toEqual({
      dissolvenza_brani_ms: 3000,
      musica_sotto_colpi: 0.5,
      soglia_colpo_s: 10,
      volume_soundboard: 1,
      salto_schede_nuove_ms: 1000,
      tema: 'base',
      decorazioni: true,
      colori_personali: { fondo: '#12131f', primario: '#4fe3d6', secondario: '#f2b33d' },
      api_audio: 'predefinita',
      qualita: 'bassa',
      frequenza_hz: null,
      buffer_ms: null,
    })
  })

  it('caricati, valgono quelli del server', async () => {
    const server = { ...PREDEFINITI_DI_FABBRICA, soglia_colpo_s: 4 }
    const p = creaPredefiniti(vi.fn().mockResolvedValue(risposta(server)))
    await p.carica()
    expect(p.valori().soglia_colpo_s).toBe(4)
  })

  it('senza server restano quelli di fabbrica', async () => {
    const p = creaPredefiniti(vi.fn().mockRejectedValue(new Error('offline')))
    await p.carica()
    expect(p.valori()).toEqual(PREDEFINITI_DI_FABBRICA)
  })

  it('carica dice se i valori del server sono stati letti davvero', async () => {
    expect(await creaPredefiniti(vi.fn().mockResolvedValue(risposta(PREDEFINITI_DI_FABBRICA))).carica()).toBe(true)
    expect(await creaPredefiniti(vi.fn().mockRejectedValue(new Error('offline'))).carica()).toBe(false)
    expect(await creaPredefiniti(vi.fn().mockResolvedValue(risposta({}, 500))).carica()).toBe(false)
  })

  it('salvare manda tutto al server e tiene la sua risposta', async () => {
    const nuovi = { ...PREDEFINITI_DI_FABBRICA, salto_schede_nuove_ms: 400 }
    const fetch = vi.fn().mockResolvedValue(risposta(nuovi))
    const p = creaPredefiniti(fetch)

    await p.salva(nuovi)

    expect(fetch).toHaveBeenCalledWith('/api/predefiniti', expect.objectContaining({ method: 'PUT' }))
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual(nuovi)
    expect(p.valori().salto_schede_nuove_ms).toBe(400)
  })

  it('un valore rifiutato dal server resta quello di prima e diventa un errore', async () => {
    const p = creaPredefiniti(vi.fn().mockResolvedValue(risposta({ detail: 'no' }, 422)))
    await expect(p.salva({ ...PREDEFINITI_DI_FABBRICA, musica_sotto_colpi: 2 })).rejects.toThrow()
    expect(p.valori().musica_sotto_colpi).toBe(0.5)
  })

  it('dopo un salvataggio fallito rilegge quelli del server, così il prossimo non rimanda i vecchi', async () => {
    const delServer = { ...PREDEFINITI_DI_FABBRICA, volume_soundboard: 0.3, frequenza_hz: 44100 as const }
    const fetch = vi.fn((_url: string, init?: RequestInit) =>
      Promise.resolve(init?.method === 'PUT' && fetch.mock.calls.length === 1 ? risposta({}, 500) : risposta(delServer)),
    )
    const p = creaPredefiniti(fetch)
    await expect(p.modifica({ tema: 'x' })).rejects.toThrow('500')
    expect(p.valori()).toEqual(delServer)
    await p.modifica({ tema: 'y' })
    const ultimo = JSON.parse(fetch.mock.calls.at(-1)![1]!.body as string)
    expect(ultimo).toEqual({ ...delServer, tema: 'y' })
  })

  it('se anche la rilettura fallisce, l’errore è quello del salvataggio e i valori restano', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(risposta({}, 500)).mockRejectedValueOnce(new Error('offline'))
    const p = creaPredefiniti(fetch)
    await expect(p.salva({ ...PREDEFINITI_DI_FABBRICA, tema: 'x' })).rejects.toThrow('500')
    expect(p.valori()).toEqual(PREDEFINITI_DI_FABBRICA)
  })

  describe('modifica', () => {
    // un server che risponde quando lo decide il test, e che tiene l'ultimo corpo ricevuto
    const serverLento = () => {
      const corpi: Predefiniti[] = []
      const rispondi: (() => void)[] = []
      const fetch = vi.fn((_url: string, init?: RequestInit) => {
        const corpo = JSON.parse(String(init?.body)) as Predefiniti
        corpi.push(corpo)
        return new Promise<Response>((fine) => rispondi.push(() => fine(risposta(corpo))))
      })
      return { fetch, corpi, rispondi }
    }
    const lascia = () => new Promise((r) => setTimeout(r, 0))

    it('due cambi ravvicinati: il secondo parte dai valori del primo, non da quelli vecchi', async () => {
      const { fetch, corpi, rispondi } = serverLento()
      const p = creaPredefiniti(fetch)
      const colori = { fondo: '#ffffff', primario: '#111111', secondario: '#222222' }

      const primo = p.modifica({ colori_personali: colori })
      const secondo = p.modifica({ decorazioni: false })
      await lascia()
      expect(fetch).toHaveBeenCalledTimes(1) // il secondo aspetta il primo
      rispondi[0]()
      await primo
      await lascia()
      rispondi[1]()
      await secondo

      expect(corpi[1]).toMatchObject({ colori_personali: colori, decorazioni: false })
      expect(p.valori()).toMatchObject({ colori_personali: colori, decorazioni: false })
    })

    it('un cambio rifiutato non blocca i successivi', async () => {
      const fetch = vi
        .fn()
        .mockResolvedValueOnce(risposta({ detail: 'no' }, 422))
        .mockImplementation(async (_u: string, init?: RequestInit) => risposta(JSON.parse(String(init?.body))))
      const p = creaPredefiniti(fetch)

      await expect(p.modifica({ musica_sotto_colpi: 2 })).rejects.toThrow()
      await p.modifica({ soglia_colpo_s: 4 })

      expect(p.valori().soglia_colpo_s).toBe(4)
      expect(p.valori().musica_sotto_colpi).toBe(0.5)
    })
  })
})
