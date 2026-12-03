import { describe, expect, it, vi } from 'vitest'
import {
  INTERVALLO_BATTITO_MS,
  avviaBattito,
  creaSessioneBrowser,
  esciDallApp,
  leggiToken,
  sonoNelBrowser,
} from './modalita-browser'

const archivio = (iniziale: Record<string, string> = {}) => {
  const dati = { ...iniziale }
  return {
    getItem: (k: string) => dati[k] ?? null,
    setItem: (k: string, v: string) => {
      dati[k] = v
    },
  }
}

describe('sonoNelBrowser', () => {
  it("è vero se il server dice che l'interfaccia sta in una scheda del browser", async () => {
    const richiesta = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ browser: true }) })
    expect(await sonoNelBrowser(richiesta)).toBe(true)
    expect(richiesta).toHaveBeenCalledWith('/api/app')
  })

  it('nella finestra desktop il pulsante «Esci» non serve', async () => {
    const richiesta = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ browser: false }) })
    expect(await sonoNelBrowser(richiesta)).toBe(false)
  })

  it('senza risposta del server (o con un errore) è falso', async () => {
    expect(await sonoNelBrowser(vi.fn().mockRejectedValue(new Error('rete')))).toBe(false)
    expect(await sonoNelBrowser(vi.fn().mockResolvedValue({ ok: false }))).toBe(false)
  })
})

describe('leggiToken', () => {
  it("prende il token dall'indirizzo e lo ricorda per la scheda", () => {
    const memoria = archivio()
    const pulisci = vi.fn()

    expect(leggiToken('?t=abc123', memoria, pulisci)).toBe('abc123')
    expect(memoria.getItem('bardloop-token')).toBe('abc123')
    expect(pulisci).toHaveBeenCalledTimes(1) // il token non resta nell'indirizzo
  })

  it("dopo un ricaricamento, senza token nell'indirizzo, usa quello ricordato", () => {
    expect(leggiToken('', archivio({ 'bardloop-token': 'abc123' }), vi.fn())).toBe('abc123')
  })

  it('senza token da nessuna parte è null', () => {
    expect(leggiToken('?altro=1', archivio(), vi.fn())).toBeNull()
  })
})

describe('creaSessioneBrowser', () => {
  const risposta = (ok: boolean, corpo: unknown = {}) => ({ ok, json: async () => corpo })

  it('il battito e «Esci» portano il token nell\'intestazione', async () => {
    const richiesta = vi.fn().mockResolvedValue(risposta(true))
    const sessione = creaSessioneBrowser(richiesta, 'abc123')

    await sessione.battito()
    await sessione.esci()

    expect(richiesta).toHaveBeenNthCalledWith(1, '/api/app/battito', {
      method: 'POST',
      headers: { 'X-Bardloop-Token': 'abc123' },
      keepalive: true,
    })
    expect(richiesta).toHaveBeenNthCalledWith(2, '/api/app/esci', {
      method: 'POST',
      headers: { 'X-Bardloop-Token': 'abc123' },
      keepalive: true,
    })
  })

  it('se il server rifiuta il token, «Esci» lo dice con parole chiare', async () => {
    const sessione = creaSessioneBrowser(
      vi.fn().mockResolvedValue(risposta(false, { detail: 'token non valido' })),
      null,
    )

    await expect(sessione.esci()).rejects.toThrow(/riapri Bardloop/)
  })
})

describe('avviaBattito', () => {
  it('batte subito e poi ogni 5 secondi, finché non si ferma', () => {
    vi.useFakeTimers()
    const batti = vi.fn()

    const ferma = avviaBattito(batti)
    expect(batti).toHaveBeenCalledTimes(1)
    vi.advanceTimersByTime(INTERVALLO_BATTITO_MS * 3)
    expect(batti).toHaveBeenCalledTimes(4)

    ferma()
    vi.advanceTimersByTime(INTERVALLO_BATTITO_MS * 3)
    expect(batti).toHaveBeenCalledTimes(4)
    vi.useRealTimers()
  })

  it('un battito perso (server lento) non ferma i successivi', async () => {
    vi.useFakeTimers()
    const batti = vi.fn().mockRejectedValue(new Error('rete'))

    avviaBattito(batti)
    await vi.advanceTimersByTimeAsync(INTERVALLO_BATTITO_MS * 2)

    expect(batti).toHaveBeenCalledTimes(3)
    vi.useRealTimers()
  })
})

describe('esciDallApp', () => {
  it("chiude l'app e lo dice", async () => {
    const esci = vi.fn().mockResolvedValue(undefined)

    expect(await esciDallApp({ esci }, { sporco: false, conferma: vi.fn() })).toBe('chiusa')
    expect(esci).toHaveBeenCalledTimes(1)
  })

  it('con modifiche non salvate chiede prima; se resti, non chiude niente', async () => {
    const esci = vi.fn()
    const conferma = vi.fn().mockReturnValue(false)

    expect(await esciDallApp({ esci }, { sporco: true, conferma })).toBe('annullata')
    expect(conferma).toHaveBeenCalledWith('La scheda ha modifiche non salvate. Uscire senza salvarle?')
    expect(esci).not.toHaveBeenCalled()
  })

  it('con modifiche non salvate e conferma, chiude', async () => {
    const esci = vi.fn().mockResolvedValue(undefined)

    expect(await esciDallApp({ esci }, { sporco: true, conferma: () => true })).toBe('chiusa')
    expect(esci).toHaveBeenCalledTimes(1)
  })

  it('senza modifiche non chiede niente', async () => {
    const conferma = vi.fn()
    await esciDallApp({ esci: vi.fn().mockResolvedValue(undefined) }, { sporco: false, conferma })
    expect(conferma).not.toHaveBeenCalled()
  })

  it("se il server rifiuta, l'errore arriva a chi chiama (compare come avviso)", async () => {
    const esci = vi.fn().mockRejectedValue(new Error('token'))

    await expect(esciDallApp({ esci }, { sporco: false, conferma: vi.fn() })).rejects.toThrow('token')
  })
})
