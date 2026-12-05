import { describe, expect, it, vi } from 'vitest'
import {
  CELLE_MINIATURA,
  duplicaTavola,
  miniatura,
  nomeCopia,
  nomeDoppio,
  nomeLibero,
  rimettiTavola,
} from './elenco-soundboard'
import type { Soundboard, Suono } from './soundboard'

const suono = (id: string, gruppo: string, extra: Partial<Suono> = {}): Suono => ({
  id,
  nome: id,
  tipo: 'colpo',
  gruppo,
  varianti: [{ file: `${id}.wav`, durata_s: 1 }],
  volume: 1,
  dissolvenza_ms: 0,
  ...extra,
})

const tavola = (id: string, nome: string, suoni: Suono[] = [], gruppi = ['A', 'B']): Soundboard => ({
  id,
  nome,
  ambientazione: 'Fantasy',
  gruppi,
  suoni,
  scene: [{ id: 'sc1', nome: 'Rissa', suoni: { s1: 0.5 } }],
  ducking: false,
})

describe('miniatura', () => {
  it('rispecchia i primi suoni nell ordine della griglia, con colore e icona', () => {
    const t = tavola('t', 'Taverna', [
      suono('s1', 'B', { colore: 'rosso', icona: 'anvil-impact' }),
      suono('s2', 'A', { colore: 'blu' }),
      suono('s3', 'A'),
    ])
    const celle = miniatura(t)
    expect(celle).toHaveLength(CELLE_MINIATURA)
    // il gruppo A viene prima del gruppo B, come nella pagina
    expect(celle[0]).toEqual({ colore: 'blu', icona: null })
    expect(celle[1]).toEqual({ colore: null, icona: null })
    expect(celle[2]).toEqual({ colore: 'rosso', icona: 'anvil-impact' })
    expect(celle.slice(3)).toEqual(Array(6).fill(null))
  })

  it('con più di nove suoni mostra solo i primi nove', () => {
    const suoni = Array.from({ length: 12 }, (_, i) => suono(`s${i}`, 'A', { colore: 'verde' }))
    const celle = miniatura(tavola('t', 'Grande', suoni))
    expect(celle).toHaveLength(CELLE_MINIATURA)
    expect(celle.every((c) => c?.colore === 'verde')).toBe(true)
  })

  it('una soundboard vuota ha nove celle vuote', () => {
    expect(miniatura(tavola('t', 'Vuota'))).toEqual(Array(CELLE_MINIATURA).fill(null))
  })
})

describe('nomi doppi', () => {
  const tavole = [tavola('a', 'Taverna'), tavola('b', 'Taverna 2'), tavola('c', 'Cripta')]

  it('riconosce un nome già usato senza badare a maiuscole e spazi', () => {
    expect(nomeDoppio('  taverna ', tavole)).toBe(true)
    expect(nomeDoppio('Foresta', tavole)).toBe(false)
  })

  it('non conta la soundboard che si sta rinominando', () => {
    expect(nomeDoppio('Taverna', tavole, 'a')).toBe(false)
    expect(nomeDoppio('Taverna', tavole, 'c')).toBe(true)
  })

  it('un nome vuoto non è doppio', () => {
    expect(nomeDoppio('   ', tavole)).toBe(false)
  })

  it('propone il primo numero libero', () => {
    expect(nomeLibero('Taverna', tavole)).toBe('Taverna 3')
    expect(nomeLibero('Foresta', tavole)).toBe('Foresta')
    expect(nomeLibero('Cripta', tavole)).toBe('Cripta 2')
  })

  it('da un nome già numerato continua la numerazione', () => {
    expect(nomeLibero('Taverna 2', tavole)).toBe('Taverna 3')
  })

  it('la copia si chiama «… copia», con il numero se serve', () => {
    expect(nomeCopia('Cripta', tavole)).toBe('Cripta copia')
    const con = [...tavole, tavola('d', 'Cripta copia')]
    expect(nomeCopia('Cripta', con)).toBe('Cripta copia 2')
  })
})

describe('rimettiTavola', () => {
  it('ricrea la soundboard con i suoi dati sotto l id nuovo che il server assegna', async () => {
    const vecchia = tavola('vecchia', 'Taverna', [suono('s1', 'A')])
    const crea = vi.fn(async (dati: { nome: string; ambientazione?: string }) => ({
      ...tavola('nuova', dati.nome),
      ambientazione: dati.ambientazione ?? null,
      suoni: [],
      scene: [],
    }))
    const salva = vi.fn()
    const rimessa = await rimettiTavola({ crea, salva }, vecchia)
    expect(crea).toHaveBeenCalledWith({ nome: 'Taverna', ambientazione: 'Fantasy' })
    expect(salva).toHaveBeenCalledWith({ ...vecchia, id: 'nuova' })
    expect(rimessa.id).toBe('nuova')
  })

  it('senza ambientazione non la manda', async () => {
    const vecchia = { ...tavola('v', 'Libera'), ambientazione: null }
    const crea = vi.fn(async () => tavola('n', 'Libera'))
    await rimettiTavola({ crea, salva: vi.fn() }, vecchia)
    expect(crea).toHaveBeenCalledWith({ nome: 'Libera', ambientazione: undefined })
  })
})

describe('duplicaTavola', () => {
  it('crea una soundboard nuova con suoni e scene della vecchia e il nome della copia', async () => {
    const vecchia = tavola('a', 'Cripta', [suono('s1', 'A')])
    const crea = vi.fn(async (dati: { nome: string }) => tavola('copia-id', dati.nome))
    const salva = vi.fn()
    const copia = await duplicaTavola({ crea, salva }, vecchia, [vecchia])
    expect(crea).toHaveBeenCalledWith({ nome: 'Cripta copia', ambientazione: 'Fantasy' })
    expect(salva).toHaveBeenCalledWith({ ...vecchia, id: 'copia-id', nome: 'Cripta copia' })
    expect(copia.id).toBe('copia-id')
  })
})
