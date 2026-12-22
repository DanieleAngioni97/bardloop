// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Playlist } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { MenuPlaylist } from './MenuPlaylist'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const PLAYLIST = { id: 'p1', nome: 'Serata', brani: [] } as unknown as Playlist

const COMANDI = { avviso: vi.fn() } as unknown as Comandi
const eliminaPlaylist = vi.fn()
const onRinomina = vi.fn()
const dopoElimina = vi.fn()

let contenitore: HTMLDivElement
let radice: Root

beforeEach(async () => {
  eliminaPlaylist.mockReset().mockResolvedValue(undefined)
  onRinomina.mockClear()
  dopoElimina.mockClear()
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
  await act(async () =>
    radice.render(
      <ComandiContesto.Provider value={COMANDI}>
        <Contesto.Provider value={{ eliminaPlaylist } as unknown as Libreria}>
          <MenuPlaylist
            playlist={PLAYLIST}
            apertura="pulsante"
            onApertura={() => {}}
            onRinomina={onRinomina}
            dopoElimina={dopoElimina}
          />
        </Contesto.Provider>
      </ComandiContesto.Provider>,
    ),
  )
})

afterEach(async () => {
  vi.restoreAllMocks()
  await act(async () => radice.unmount())
  contenitore.remove()
})

const voce = (nome: string) =>
  Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === nome)!

describe('MenuPlaylist', () => {
  it('ha Rinomina ed Elimina, e solo Elimina è in rosso (classe pericolo)', () => {
    expect(Array.from(contenitore.querySelectorAll('[role="menuitem"]'), (v) => v.textContent)).toEqual(['Rinomina', 'Elimina'])
    expect(voce('Elimina').classList.contains('pericolo')).toBe(true)
    expect(voce('Rinomina').classList.contains('pericolo')).toBe(false)
  })

  it('Rinomina chiama onRinomina', async () => {
    await act(async () => voce('Rinomina').click())
    expect(onRinomina).toHaveBeenCalledOnce()
  })

  it('Elimina chiede conferma con il nome della playlist, poi elimina e avvisa dopoElimina', async () => {
    const conferma = vi.spyOn(window, 'confirm').mockReturnValue(true)
    await act(async () => voce('Elimina').click())
    expect(conferma).toHaveBeenCalledOnce()
    expect(conferma.mock.calls[0][0]).toContain('"Serata"')
    expect(eliminaPlaylist).toHaveBeenCalledWith('p1')
    expect(dopoElimina).toHaveBeenCalledOnce()
  })

  it('se la conferma è negata non elimina nulla', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    await act(async () => voce('Elimina').click())
    expect(eliminaPlaylist).not.toHaveBeenCalled()
    expect(dopoElimina).not.toHaveBeenCalled()
  })
})
