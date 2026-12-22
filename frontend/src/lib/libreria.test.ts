import { describe, expect, it } from 'vitest'
import type { Brano } from '../api'
import { artisti, cerca, conteggio, durataTotale } from './libreria'
import { avanti, indietro, inizio, vai } from './navigazione'

const brano = (id: string, artista: string, album_id: string, extra: Partial<Brano> = {}): Brano => ({
  id,
  percorso: `${id}.mp3`,
  titolo: id,
  artista,
  album: album_id,
  durata_s: 60,
  ha_scheda: false,
  sezioni: [],
  preferito: false,
  album_id,
  ...extra,
})

describe('artisti', () => {
  it('raggruppa per artista del brano, in ordine alfabetico, con i suoi album', () => {
    const lista = artisti([
      brano('a', 'Zeta', 'ost'),
      brano('b', 'alfa', 'ost'),
      brano('c', 'alfa', 'altro'),
      brano('d', '', 'ost'),
    ])
    expect(lista.map((a) => a.nome)).toEqual(['alfa', 'Zeta'])
    expect(lista[0]).toEqual({ nome: 'alfa', brani: ['b', 'c'], album: ['ost', 'altro'], copertina: 'b' })
  })
})

describe('durataTotale', () => {
  it('scrive minuti, e ore quando servono', () => {
    expect(durataTotale([brano('a', '', ''), brano('b', '', '', { durata_s: 100 })])).toBe('3 min')
    expect(durataTotale([brano('a', '', '', { durata_s: 3 * 3600 + 15 * 60 })])).toBe('3 h 15 min')
    expect(durataTotale([])).toBe('0 min')
  })
})

describe('cerca', () => {
  it('trova titolo, artista e album senza badare a maiuscole e accenti', () => {
    const lista = [
      brano('Notte al porto', 'Autrice', 'x', { album: 'Colonna sonora' }),
      brano('Città', 'Benoît', 'y'),
    ]
    expect(cerca(lista, 'colonna').map((b) => b.id)).toEqual(['Notte al porto'])
    expect(cerca(lista, 'benoit citta').map((b) => b.id)).toEqual(['Città'])
    expect(cerca(lista, '  ')).toEqual(lista)
  })
})

describe('navigazione', () => {
  it('va avanti e indietro come un browser e taglia il futuro a ogni nuova pagina', () => {
    let n = inizio({ tipo: 'album' })
    n = vai(n, { tipo: 'album-dettaglio', id: 'ost' })
    n = vai(n, { tipo: 'artisti' })
    n = indietro(n)
    expect(n.pagine[n.indice]).toEqual({ tipo: 'album-dettaglio', id: 'ost' })
    n = avanti(n)
    expect(n.pagine[n.indice]).toEqual({ tipo: 'artisti' })
    n = indietro(indietro(n))
    n = vai(n, { tipo: 'preferiti' })
    expect(n.pagine).toEqual([{ tipo: 'album' }, { tipo: 'preferiti' }])
    expect(indietro(indietro(n)).indice).toBe(0)
    expect(avanti(n)).toBe(n)
  })

  it('non duplica la pagina in cui si è già', () => {
    const n = vai(inizio({ tipo: 'album' }), { tipo: 'album' })
    expect(n.pagine).toHaveLength(1)
  })
})

describe('conteggio', () => {
  it('usa il singolare per un brano', () => {
    expect(conteggio(1)).toBe('1 brano')
    expect(conteggio(0)).toBe('0 brani')
    expect(conteggio(16)).toBe('16 brani')
  })
})
