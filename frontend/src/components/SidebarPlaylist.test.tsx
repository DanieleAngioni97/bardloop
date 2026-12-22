// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ComandiContesto, type Comandi } from '../comandi'
import { Contesto, type Libreria } from '../libreria-contesto'
import type { Pagina } from '../lib/navigazione'
import { Sidebar } from './Sidebar'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const vai = vi.fn()
let contenitore: HTMLDivElement
let radice: Root

async function monta(pagina: Pagina) {
  await act(async () =>
    radice.render(
      <ComandiContesto.Provider value={{ vai, avviso: vi.fn(), azione: vi.fn() } as unknown as Comandi}>
        <Contesto.Provider value={{ playlist: [], preferiti: [], perId: new Map() } as unknown as Libreria}>
          <Sidebar pagina={pagina} inCoda={0} collegato esci={null} />
        </Contesto.Provider>
      </ComandiContesto.Provider>,
    ),
  )
}

const voce = () =>
  Array.from(contenitore.querySelectorAll<HTMLButtonElement>('button.voce')).find((b) => b.textContent === 'Playlist')

beforeEach(() => {
  vai.mockReset()
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
})

describe('Sidebar: voce «Playlist»', () => {
  it('sta tra Brani e Soundboard e apre la griglia delle playlist', async () => {
    await monta({ tipo: 'album' })
    const nomi = Array.from(contenitore.querySelectorAll('button.voce'), (b) => b.textContent)
    expect(nomi.slice(0, 5)).toEqual(['Album', 'Artisti', 'Brani', 'Playlist', 'Soundboard'])
    await act(async () => voce()!.click())
    expect(vai).toHaveBeenCalledWith({ tipo: 'playlist-tutte' })
  })

  it('è evidenziata solo sulla griglia delle playlist', async () => {
    await monta({ tipo: 'playlist-tutte' })
    expect(voce()!.className).toBe('voce attiva')
    expect(voce()!.getAttribute('aria-current')).toBe('page')
    await monta({ tipo: 'album' })
    expect(voce()!.className).toBe('voce')
  })
})
