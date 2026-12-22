import { describe, expect, it } from 'vitest'
import type { Brano } from '../api'
import { ordinamentoDi, ordineIndici, prossimoOrdinamento, testoConOrdinamento } from './ordina-brani'

const brano = (titolo: string, extra: Partial<Brano> = {}): Brano => ({
  id: titolo,
  percorso: `${titolo}.mp3`,
  titolo,
  artista: 'Artista',
  album: 'Album',
  durata_s: 200,
  ha_scheda: false,
  sezioni: [],
  preferito: false,
  album_id: 'album',
  ...extra,
})

const titoli = (brani: Brano[], indici: number[]) => indici.map((i) => brani[i].titolo)

describe('prossimoOrdinamento', () => {
  it('crescente, poi decrescente, poi di nuovo l’ordine naturale', () => {
    const uno = prossimoOrdinamento(null, 'titolo')
    expect(uno).toEqual({ colonna: 'titolo', direzione: 'asc' })
    const due = prossimoOrdinamento(uno, 'titolo')
    expect(due).toEqual({ colonna: 'titolo', direzione: 'desc' })
    expect(prossimoOrdinamento(due, 'titolo')).toBeNull()
  })

  it('un’altra colonna riparte da crescente', () => {
    expect(prossimoOrdinamento({ colonna: 'titolo', direzione: 'desc' }, 'durata')).toEqual({
      colonna: 'durata',
      direzione: 'asc',
    })
  })
})

describe('ordineIndici', () => {
  it('senza ordinamento è l’ordine naturale', () => {
    expect(ordineIndici([brano('b'), brano('a')], null)).toEqual([0, 1])
  })

  it('confronta in italiano senza distinguere maiuscole e accenti', () => {
    const brani = [brano('zeta'), brano('Èco'), brano('albero'), brano('Eco2'), brano('Ape')]
    const asc = ordineIndici(brani, { colonna: 'titolo', direzione: 'asc' })
    expect(titoli(brani, asc)).toEqual(['albero', 'Ape', 'Èco', 'Eco2', 'zeta'])
    const desc = ordineIndici(brani, { colonna: 'titolo', direzione: 'desc' })
    expect(titoli(brani, desc)).toEqual(['zeta', 'Eco2', 'Èco', 'Ape', 'albero'])
  })

  it('i numeri nei titoli si confrontano come numeri', () => {
    const brani = [brano('Traccia 10'), brano('Traccia 9'), brano('Traccia 1')]
    expect(titoli(brani, ordineIndici(brani, { colonna: 'titolo', direzione: 'asc' }))).toEqual([
      'Traccia 1',
      'Traccia 9',
      'Traccia 10',
    ])
  })

  it('a parità resta l’ordine naturale, in entrambi i sensi', () => {
    const brani = [brano('x', { artista: 'Bianchi' }), brano('y', { artista: 'bianchi' }), brano('z', { artista: 'Álvaro' })]
    expect(titoli(brani, ordineIndici(brani, { colonna: 'artista', direzione: 'asc' }))).toEqual(['z', 'x', 'y'])
    expect(titoli(brani, ordineIndici(brani, { colonna: 'artista', direzione: 'desc' }))).toEqual(['x', 'y', 'z'])
  })

  it('l’album si ordina per nome, la durata per secondi', () => {
    const brani = [
      brano('a', { album: 'Secondo', durata_s: 90.5 }),
      brano('b', { album: 'Primo', durata_s: 300 }),
      brano('c', { album: 'terzo', durata_s: 100 }),
    ]
    expect(titoli(brani, ordineIndici(brani, { colonna: 'album', direzione: 'asc' }))).toEqual(['b', 'a', 'c'])
    expect(titoli(brani, ordineIndici(brani, { colonna: 'durata', direzione: 'asc' }))).toEqual(['a', 'c', 'b'])
    expect(titoli(brani, ordineIndici(brani, { colonna: 'durata', direzione: 'desc' }))).toEqual(['b', 'c', 'a'])
  })
})

describe('ordinamento ricordato per vista', () => {
  it('si scrive e si rilegge per la sua vista, senza toccare le altre', () => {
    const a = testoConOrdinamento(null, 'brani', { colonna: 'album', direzione: 'desc' })
    const b = testoConOrdinamento(a, 'playlist:p1', { colonna: 'durata', direzione: 'asc' })
    expect(ordinamentoDi(b, 'brani')).toEqual({ colonna: 'album', direzione: 'desc' })
    expect(ordinamentoDi(b, 'playlist:p1')).toEqual({ colonna: 'durata', direzione: 'asc' })
    expect(ordinamentoDi(b, 'preferiti')).toBeNull()
  })

  it('tornare all’ordine naturale cancella la voce', () => {
    const a = testoConOrdinamento(null, 'brani', { colonna: 'titolo', direzione: 'asc' })
    const b = testoConOrdinamento(a, 'brani', null)
    expect(ordinamentoDi(b, 'brani')).toBeNull()
    expect(b).toBe('{}')
  })

  it('un testo mancante o rovinato vale come nessun ordinamento', () => {
    expect(ordinamentoDi(null, 'brani')).toBeNull()
    expect(ordinamentoDi('non json', 'brani')).toBeNull()
    expect(ordinamentoDi('[1,2]', 'brani')).toBeNull()
    expect(ordinamentoDi('{"brani":{"colonna":"cuore","direzione":"asc"}}', 'brani')).toBeNull()
    expect(ordinamentoDi('{"brani":{"colonna":"titolo","direzione":"su"}}', 'brani')).toBeNull()
    expect(testoConOrdinamento('non json', 'brani', { colonna: 'titolo', direzione: 'asc' })).toBe(
      '{"brani":{"colonna":"titolo","direzione":"asc"}}',
    )
  })
})
