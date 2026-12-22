import { describe, expect, it, vi } from 'vitest'
import { apiDesktop, scegliCartella, segnaModifiche } from './desktop'

describe('apiDesktop', () => {
  it('nel browser non c\'è: i pulsanti "Scegli" non compaiono', () => {
    expect(apiDesktop({})).toBeNull()
  })

  it("nell'app desktop è l'API esposta da pywebview", () => {
    const api = { scegli_cartella: vi.fn() }
    expect(apiDesktop({ pywebview: { api } })).toBe(api)
  })
})

describe('scegliCartella', () => {
  it('salva la cartella scelta e lo dice', async () => {
    const api = { scegli_cartella: vi.fn().mockResolvedValue('/Users/io/repo') }

    const esito = await scegliCartella(api, 'cartella_dati')

    expect(api.scegli_cartella).toHaveBeenCalledWith('cartella_dati')
    expect(esito).toEqual({ cartella: '/Users/io/repo', avviso: "Cartella salvata: vale dalla prossima apertura dell'app" })
  })

  it('se la scelta si annulla non cambia nulla', async () => {
    const api = { scegli_cartella: vi.fn().mockResolvedValue(null) }

    expect(await scegliCartella(api, 'libreria')).toBeNull()
  })
})

describe('segnaModifiche', () => {
  it("dice all'app desktop se la scheda ha modifiche non salvate, per l'avviso alla chiusura", () => {
    const api = { scegli_cartella: vi.fn(), segna_modifiche: vi.fn() }
    segnaModifiche(true, { pywebview: { api } })
    segnaModifiche(false, { pywebview: { api } })
    expect(api.segna_modifiche.mock.calls).toEqual([[true], [false]])
  })

  it('nel browser non fa niente', () => {
    expect(() => segnaModifiche(true, {})).not.toThrow()
  })
})
