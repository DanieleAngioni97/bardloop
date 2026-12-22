// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import type { Playlist } from '../api'
import { conRecente, gruppiPlaylist, idRecenti, leggiRecenti, MAX_RECENTI_MOSTRATE, registraRecente } from './playlist-recenti'

const pl = (id: string): Playlist => ({ id, nome: `Playlist ${id}`, brani: [] })

describe('idRecenti', () => {
  it('senza nulla di salvato, nessuna playlist recente', () => {
    expect(idRecenti(null)).toEqual([])
  })

  it('legge gli id salvati, dal più recente', () => {
    expect(idRecenti('["b","a"]')).toEqual(['b', 'a'])
  })

  it('un testo rovinato o di forma sbagliata vale come vuoto', () => {
    expect(idRecenti('non json')).toEqual([])
    expect(idRecenti('{"a":1}')).toEqual([])
    expect(idRecenti('["a",3,null,"b"]')).toEqual(['a', 'b'])
  })
})

describe('conRecente', () => {
  it('mette la playlist in cima', () => {
    expect(idRecenti(conRecente('["b","a"]', 'c'))).toEqual(['c', 'b', 'a'])
  })

  it('una playlist già presente risale in cima senza doppioni', () => {
    expect(idRecenti(conRecente('["b","a","c"]', 'c'))).toEqual(['c', 'b', 'a'])
  })

  it('tiene solo le ultime, senza far crescere il testo salvato', () => {
    let testo: string | null = null
    for (let i = 0; i < 30; i++) testo = conRecente(testo, `p${i}`)
    const id = idRecenti(testo)
    expect(id[0]).toBe('p29')
    expect(id.length).toBeGreaterThanOrEqual(MAX_RECENTI_MOSTRATE)
    expect(id.length).toBeLessThan(30)
  })
})

describe('registraRecente e leggiRecenti', () => {
  it('l’ultima playlist usata passa in cima, e resta nelle preferenze', () => {
    localStorage.clear()
    registraRecente('a')
    registraRecente('b')
    registraRecente('a')
    expect(leggiRecenti()).toEqual(['a', 'b'])
    expect(idRecenti(localStorage.getItem('lettore.playlistRecenti'))).toEqual(['a', 'b'])
  })
})

describe('gruppiPlaylist', () => {
  const tutte = ['a', 'b', 'c', 'd', 'e', 'f', 'g'].map(pl)

  it('le recenti in ordine di uso, le altre come nella barra laterale', () => {
    const g = gruppiPlaylist(tutte, ['d', 'b'])
    expect(g.recenti.map((p) => p.id)).toEqual(['d', 'b'])
    expect(g.altre.map((p) => p.id)).toEqual(['a', 'c', 'e', 'f', 'g'])
  })

  it('al massimo cinque recenti: le altre restano tra «tutte»', () => {
    const g = gruppiPlaylist(tutte, ['g', 'f', 'e', 'd', 'c', 'b'])
    expect(g.recenti.map((p) => p.id)).toEqual(['g', 'f', 'e', 'd', 'c'])
    expect(g.altre.map((p) => p.id)).toEqual(['a', 'b'])
  })

  it('una playlist eliminata nel frattempo non compare tra le recenti', () => {
    const g = gruppiPlaylist(tutte, ['zzz', 'b'])
    expect(g.recenti.map((p) => p.id)).toEqual(['b'])
  })

  it('la playlist esclusa (quella che si sta guardando) non compare in nessun gruppo', () => {
    const g = gruppiPlaylist(tutte, ['b', 'c'], 'b')
    expect(g.recenti.map((p) => p.id)).toEqual(['c'])
    expect([...g.recenti, ...g.altre].map((p) => p.id)).not.toContain('b')
    expect(g.altre).toHaveLength(5)
  })

  it('senza recenti, il gruppo delle recenti è vuoto', () => {
    expect(gruppiPlaylist(tutte, []).recenti).toEqual([])
  })
})
