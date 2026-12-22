// @vitest-environment jsdom
import { act, useEffect } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Playlist } from './api'
import { LibreriaProvider } from './libreria'
import { useLibreria, type Libreria } from './libreria-contesto'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const mock = vi.hoisted(() => ({
  playlist: vi.fn(),
  salvaPlaylist: vi.fn(),
}))

vi.mock('./api', () => ({
  api: {
    brani: async () => [],
    album: async () => [],
    preferiti: async () => [],
    playlist: mock.playlist,
    salvaPlaylist: mock.salvaPlaylist,
  },
}))

const VECCHIA: Playlist = { id: 'p', nome: 'Mia', brani: ['a', 'b', 'c'] }
const NUOVA: Playlist = { id: 'p', nome: 'Mia', brani: ['b', 'c', 'a'] }

let contenitore: HTMLDivElement
let radice: Root
let libreria: Libreria

function Spia() {
  const attuale = useLibreria()
  useEffect(() => {
    libreria = attuale
  })
  return null
}

const ordine = () => libreria.playlist[0].brani

beforeEach(async () => {
  mock.playlist.mockReset()
  mock.salvaPlaylist.mockReset()
  mock.playlist.mockResolvedValue([VECCHIA])
  contenitore = document.createElement('div')
  radice = createRoot(contenitore)
  await act(async () =>
    radice.render(
      <LibreriaProvider avviso={() => {}} pronta>
        <Spia />
      </LibreriaProvider>,
    ),
  )
})

afterEach(async () => {
  await act(async () => radice.unmount())
})

describe('salvataggio di una playlist', () => {
  it('manda il PUT con l’ordine nuovo e dopo la ricarica l’ordine è quello salvato', async () => {
    mock.salvaPlaylist.mockResolvedValue(NUOVA)
    mock.playlist.mockResolvedValue([NUOVA])
    expect(ordine()).toEqual(['a', 'b', 'c'])
    await act(async () => libreria.salvaPlaylist(NUOVA))
    expect(mock.salvaPlaylist).toHaveBeenCalledWith(NUOVA)
    expect(ordine()).toEqual(['b', 'c', 'a'])
  })

  it('mostra l’ordine nuovo subito, senza aspettare la risposta del server', async () => {
    let finisce = () => {}
    mock.salvaPlaylist.mockReturnValue(new Promise<void>((ok) => (finisce = ok)))
    mock.playlist.mockResolvedValue([NUOVA])
    let salvataggio: Promise<void> = Promise.resolve()
    await act(async () => {
      salvataggio = libreria.salvaPlaylist(NUOVA)
    })
    expect(ordine()).toEqual(['b', 'c', 'a'])
    await act(async () => {
      finisce()
      await salvataggio
    })
    expect(ordine()).toEqual(['b', 'c', 'a'])
  })

  it('se il salvataggio fallisce torna all’ordine del server e l’errore arriva a chi ha chiamato', async () => {
    mock.salvaPlaylist.mockRejectedValue(new Error('disco pieno'))
    let errore: unknown
    await act(async () => {
      await libreria.salvaPlaylist(NUOVA).catch((e) => (errore = e))
    })
    expect((errore as Error).message).toBe('disco pieno')
    expect(ordine()).toEqual(['a', 'b', 'c'])
  })
})
