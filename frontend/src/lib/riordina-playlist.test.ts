import { describe, expect, it } from 'vitest'
import {
  gruppoCambia,
  indiceFinale,
  indiciReali,
  playlistGruppoSpostata,
  playlistSpostata,
  postoDiRilascio,
  sposta,
  spostaGruppo,
} from './riordina-playlist'

describe('spostaGruppo', () => {
  const abcdef = ['a', 'b', 'c', 'd', 'e', 'f']

  it('porta il gruppo in fondo, mantenendo l’ordine relativo', () => {
    expect(spostaGruppo(abcdef, [0, 2], 6)).toEqual({ lista: ['b', 'd', 'e', 'f', 'a', 'c'], indici: [4, 5] })
  })

  it('porta il gruppo in cima', () => {
    expect(spostaGruppo(abcdef, [3, 5], 0)).toEqual({ lista: ['d', 'f', 'a', 'b', 'c', 'e'], indici: [0, 1] })
  })

  it('lo lascia prima della riga indicata, anche a metà elenco', () => {
    expect(spostaGruppo(abcdef, [0, 1], 4)).toEqual({ lista: ['c', 'd', 'a', 'b', 'e', 'f'], indici: [2, 3] })
    expect(spostaGruppo(abcdef, [4, 5], 1)).toEqual({ lista: ['a', 'e', 'f', 'b', 'c', 'd'], indici: [1, 2] })
  })

  it('un posto dentro o accanto al gruppo compatto non cambia niente', () => {
    for (const posto of [1, 2, 3]) expect(spostaGruppo(abcdef, [1, 2], posto).lista).toEqual(abcdef)
    expect(gruppoCambia(6, [1, 2], 2)).toBe(false)
    expect(gruppoCambia(6, [1, 2], 4)).toBe(true)
  })

  it('un gruppo con buchi si riunisce attorno al posto di rilascio', () => {
    expect(spostaGruppo(abcdef, [0, 2], 1)).toEqual({ lista: ['a', 'c', 'b', 'd', 'e', 'f'], indici: [0, 1] })
    expect(gruppoCambia(6, [0, 2], 1)).toBe(true)
  })

  it('con elementi uguali sposta le righe indicate', () => {
    expect(spostaGruppo(['a', 'b', 'a', 'c'], [2, 3], 0).lista).toEqual(['a', 'c', 'a', 'b'])
  })
})

describe('playlistGruppoSpostata', () => {
  const PL = (...brani: string[]) => ({ id: 'p', nome: 'Mia', brani })

  it('sposta il gruppo nella playlist e dice null se non cambia', () => {
    expect(playlistGruppoSpostata(PL('a', 'b', 'c', 'd'), ['a', 'b', 'c', 'd'], [0, 1], 4)).toEqual(PL('c', 'd', 'a', 'b'))
    expect(playlistGruppoSpostata(PL('a', 'b', 'c', 'd'), ['a', 'b', 'c', 'd'], [1, 2], 2)).toBeNull()
  })

  it('i brani non più in libreria restano nella playlist, accanto al vicino che avevano', () => {
    // visibili a, b, c; la playlist ha anche x tra a e b
    expect(playlistGruppoSpostata(PL('a', 'x', 'b', 'c'), ['a', 'b', 'c'], [0, 1], 3)).toEqual(PL('x', 'c', 'a', 'b'))
    expect(playlistGruppoSpostata(PL('a', 'x', 'b', 'c'), ['a', 'b', 'c'], [2], 0)).toEqual(PL('c', 'a', 'x', 'b'))
  })

  it('in fondo, il gruppo sta subito dopo l’ultima riga visibile che resta', () => {
    expect(playlistGruppoSpostata(PL('a', 'b', 'x'), ['a', 'b'], [0], 2)).toEqual(PL('b', 'a', 'x'))
  })

  it('con brani duplicati usa le posizioni, non gli id', () => {
    expect(playlistGruppoSpostata(PL('a', 'b', 'a'), ['a', 'b', 'a'], [1, 2], 0)).toEqual(PL('b', 'a', 'a'))
  })

  it('niente da fare se la playlist non corrisponde alle righe visibili o se tutto è selezionato', () => {
    expect(playlistGruppoSpostata(PL('a', 'b'), ['a', 'z'], [0], 2)).toBeNull()
    expect(playlistGruppoSpostata(PL('a', 'b'), ['a', 'b'], [0, 1], 2)).toBeNull()
  })
})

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
