// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Playlist } from '../../api'
import { leggiRecenti } from '../../lib/playlist-recenti'
import { aggiungiAPlaylist } from './azioniPlaylist'

const PLAYLIST: Playlist = { id: 'p1', nome: 'Prima', brani: ['a', 'b'] }

const salva = vi.fn(async (_p: Playlist) => {})
const avviso = vi.fn()

beforeEach(() => {
  localStorage.clear()
  salva.mockClear()
  avviso.mockClear()
})

describe('aggiungiAPlaylist', () => {
  it('un brano nuovo va in fondo e lo dice', async () => {
    await aggiungiAPlaylist(PLAYLIST, ['c'], salva, avviso)

    expect(salva).toHaveBeenCalledExactlyOnceWith({ ...PLAYLIST, brani: ['a', 'b', 'c'] })
    expect(avviso).toHaveBeenCalledExactlyOnceWith('Aggiunto a Prima')
  })

  it('un brano già presente non si aggiunge: solo l’avviso, nessuna chiamata al server', async () => {
    await aggiungiAPlaylist(PLAYLIST, ['b'], salva, avviso)

    expect(salva).not.toHaveBeenCalled()
    expect(avviso).toHaveBeenCalledExactlyOnceWith('Già in Prima')
  })

  it('più brani nuovi: tutti in fondo, nell’ordine dato', async () => {
    await aggiungiAPlaylist(PLAYLIST, ['d', 'c'], salva, avviso)

    expect(salva).toHaveBeenCalledExactlyOnceWith({ ...PLAYLIST, brani: ['a', 'b', 'd', 'c'] })
    expect(avviso).toHaveBeenCalledExactlyOnceWith('2 aggiunti a Prima')
  })

  it('misti: aggiunge solo i nuovi e dice quanti c’erano già', async () => {
    await aggiungiAPlaylist(PLAYLIST, ['c', 'a', 'd'], salva, avviso)

    expect(salva).toHaveBeenCalledExactlyOnceWith({ ...PLAYLIST, brani: ['a', 'b', 'c', 'd'] })
    expect(avviso).toHaveBeenCalledExactlyOnceWith('2 aggiunti a Prima, 1 era già presente')
  })

  it('misti con più presenti: il plurale concorda', async () => {
    await aggiungiAPlaylist(PLAYLIST, ['a', 'b', 'c'], salva, avviso)

    expect(avviso).toHaveBeenCalledExactlyOnceWith('Aggiunto a Prima, 2 erano già presenti')
  })

  it('tutti presenti, più di uno: un solo avviso, nessuna chiamata al server', async () => {
    await aggiungiAPlaylist(PLAYLIST, ['a', 'b'], salva, avviso)

    expect(salva).not.toHaveBeenCalled()
    expect(avviso).toHaveBeenCalledExactlyOnceWith('Erano già tutti in Prima')
  })

  it('lo stesso id ripetuto nella richiesta si aggiunge una volta sola', async () => {
    await aggiungiAPlaylist(PLAYLIST, ['c', 'c'], salva, avviso)

    expect(salva).toHaveBeenCalledExactlyOnceWith({ ...PLAYLIST, brani: ['a', 'b', 'c'] })
    expect(avviso).toHaveBeenCalledExactlyOnceWith('Aggiunto a Prima')
  })

  it('una playlist che ha già doppioni resta com’è: si aggiunge in fondo senza toccarli', async () => {
    const conDoppione: Playlist = { ...PLAYLIST, brani: ['a', 'b', 'a'] }

    await aggiungiAPlaylist(conDoppione, ['c'], salva, avviso)

    expect(salva).toHaveBeenCalledExactlyOnceWith({ ...conDoppione, brani: ['a', 'b', 'a', 'c'] })
  })

  it('se il salvataggio fallisce l’errore arriva a chi chiama e non c’è avviso di successo', async () => {
    salva.mockRejectedValueOnce(new Error('Disco pieno'))

    await expect(aggiungiAPlaylist(PLAYLIST, ['c'], salva, avviso)).rejects.toThrow('Disco pieno')
    expect(avviso).not.toHaveBeenCalled()
  })
})

describe('aggiungiAPlaylist: le playlist usate di recente', () => {
  const ALTRA: Playlist = { id: 'p2', nome: 'Seconda', brani: [] }

  it('un’aggiunta riuscita segna la playlist come usata ora, in cima alle altre', async () => {
    await aggiungiAPlaylist(ALTRA, ['c'], salva, avviso)
    await aggiungiAPlaylist(PLAYLIST, ['c'], salva, avviso)

    expect(leggiRecenti()).toEqual(['p1', 'p2'])
  })

  it('se il brano c’era già non si aggiunge niente e la playlist non conta come usata', async () => {
    await aggiungiAPlaylist(PLAYLIST, ['a'], salva, avviso)

    expect(leggiRecenti()).toEqual([])
  })

  it('se il salvataggio fallisce la playlist non conta come usata', async () => {
    salva.mockRejectedValueOnce(new Error('Disco pieno'))

    await aggiungiAPlaylist(PLAYLIST, ['c'], salva, avviso).catch(() => {})

    expect(leggiRecenti()).toEqual([])
  })
})
