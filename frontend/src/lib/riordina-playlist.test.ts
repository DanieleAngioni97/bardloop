import { describe, expect, it } from 'vitest'
import { indiceFinale, indiciReali, playlistSpostata, postoDiRilascio, sposta } from './riordina-playlist'

describe('sposta', () => {
  it('porta l’elemento alla posizione finale indicata, in avanti e indietro', () => {
    expect(sposta(['a', 'b', 'c', 'd'], 0, 2)).toEqual(['b', 'c', 'a', 'd'])
    expect(sposta(['a', 'b', 'c', 'd'], 3, 1)).toEqual(['a', 'd', 'b', 'c'])
  })

  it('restituisce la stessa lista se non c’è niente da fare', () => {
    const lista = ['a', 'b']
    expect(sposta(lista, 1, 1)).toBe(lista)
    expect(sposta(lista, -1, 0)).toBe(lista)
    expect(sposta(lista, 0, 2)).toBe(lista)
  })

  it('con brani duplicati sposta quello indicato dalla posizione, non il primo con lo stesso id', () => {
    expect(sposta(['a', 'b', 'a', 'c'], 2, 0)).toEqual(['a', 'a', 'b', 'c'])
    expect(sposta(['a', 'b', 'a', 'c'], 0, 3)).toEqual(['b', 'a', 'c', 'a'])
    expect(sposta(['a', 'a', 'b'], 1, 2)).toEqual(['a', 'b', 'a'])
  })
})

describe('posto di rilascio', () => {
  const righe = [
    { top: 0, bottom: 40 },
    { top: 40, bottom: 80 },
    { top: 80, bottom: 120 },
  ]

  it('è il posto prima della riga di cui il puntatore ha superato la metà', () => {
    expect(postoDiRilascio(-10, righe)).toBe(0)
    expect(postoDiRilascio(19, righe)).toBe(0)
    expect(postoDiRilascio(21, righe)).toBe(1)
    expect(postoDiRilascio(61, righe)).toBe(2)
    expect(postoDiRilascio(101, righe)).toBe(3)
    expect(postoDiRilascio(500, righe)).toBe(3)
  })

  it('senza righe è 0', () => {
    expect(postoDiRilascio(10, [])).toBe(0)
  })
})

describe('indice finale', () => {
  it('toglie il posto lasciato libero dall’elemento che si sposta', () => {
    expect(indiceFinale(0, 3)).toBe(2)
    expect(indiceFinale(2, 0)).toBe(0)
    expect(indiceFinale(1, 1)).toBe(1)
    expect(indiceFinale(1, 2)).toBe(1)
  })
})

describe('indici reali', () => {
  it('associa ogni brano visibile alla sua posizione nella playlist, saltando i brani non più in libreria', () => {
    expect(indiciReali(['a', 'x', 'b', 'a', 'y'], ['a', 'b', 'a'])).toEqual([0, 2, 3])
  })

  it('con tutti i brani presenti è l’identità', () => {
    expect(indiciReali(['a', 'b', 'a'], ['a', 'b', 'a'])).toEqual([0, 1, 2])
  })
})

describe('playlist spostata', () => {
  const p = { id: 'p', nome: 'Mia', brani: ['a', 'x', 'b', 'a', 'y'] }

  it('riordina i brani visibili e lascia al loro posto relativo quelli mancanti', () => {
    // visibili: a b a; il secondo a (indice 2) va in cima
    const nuova = playlistSpostata(p, ['a', 'b', 'a'], 2, 0)
    expect(nuova).toEqual({ id: 'p', nome: 'Mia', brani: ['a', 'a', 'x', 'b', 'y'] })
    // nessun brano perso: stessi elementi, stesso numero
    expect([...nuova!.brani].sort()).toEqual([...p.brani].sort())
  })

  it('è null se la posizione non cambia o è fuori dall’elenco', () => {
    expect(playlistSpostata(p, ['a', 'b', 'a'], 1, 1)).toBeNull()
    expect(playlistSpostata(p, ['a', 'b', 'a'], 0, 3)).toBeNull()
    expect(playlistSpostata(p, ['a', 'b', 'a'], -1, 0)).toBeNull()
  })
})
