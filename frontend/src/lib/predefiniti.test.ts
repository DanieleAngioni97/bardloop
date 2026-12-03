import { describe, expect, it, vi } from 'vitest'
import { creaPredefiniti, PREDEFINITI_DI_FABBRICA } from './predefiniti'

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
})
