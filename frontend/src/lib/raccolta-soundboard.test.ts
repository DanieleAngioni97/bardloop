import { describe, expect, it } from 'vitest'
import { ALTRE, ambientazioniUsate, perAmbientazione } from './raccolta-soundboard'

const tavola = (id: string, ambientazione: string | null = null) => ({ id, nome: id, ambientazione })

describe('perAmbientazione', () => {
  it('raggruppa in ordine alfabetico, le soundboard senza ambientazione in fondo tra le Altre', () => {
    const gruppi = perAmbientazione([
      tavola('nave'),
      tavola('rocca', 'Fantasy'),
      tavola('fabbrica', 'Steampunk'),
      tavola('taverna', 'Fantasy'),
    ])
    expect(gruppi.map((g) => [g.ambientazione, g.tavole.map((t) => t.id)])).toEqual([
      ['Fantasy', ['rocca', 'taverna']],
      ['Steampunk', ['fabbrica']],
      [ALTRE, ['nave']],
    ])
  })

  it('tratta come la stessa ambientazione i nomi che differiscono per maiuscole e spazi', () => {
    const gruppi = perAmbientazione([tavola('a', 'fantasy '), tavola('b', 'Fantasy')])
    expect(gruppi).toHaveLength(1)
    expect(gruppi[0].tavole.map((t) => t.id)).toEqual(['a', 'b'])
  })

  it('un nome vuoto vale come nessuna ambientazione', () => {
    expect(perAmbientazione([tavola('a', '  ')])[0].ambientazione).toBe(ALTRE)
  })
})

describe('ambientazioniUsate', () => {
  it('una volta sola, senza il gruppo delle senza ambientazione', () => {
    const tavole = [tavola('a', 'Fantasy'), tavola('b', 'fantasy '), tavola('c'), tavola('d', 'Steampunk')]
    expect(ambientazioniUsate(tavole)).toEqual(['Fantasy', 'Steampunk'])
  })
})
