// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Brano } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { MenuBrano } from './MenuBrano'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const BRANO: Brano = {
  id: 'a',
  percorso: 'a.mp3',
  titolo: 'Brano A',
  artista: 'Artista',
  album: 'Album',
  durata_s: 200,
  ha_scheda: false,
  sezioni: [],
  preferito: false,
  album_id: 'album',
}

const azione = vi.fn()
const COMANDI: Comandi = {
  azione,
  vai: () => {},
  apriScheda: () => {},
  avviso: () => {},
  branoCorrente: null,
  suona: false,
  ascolto: { brano: null, sezione: null, inAttesa: null, passaggio: null },
}

let contenitore: HTMLDivElement
let radice: Root

beforeEach(async () => {
  azione.mockClear()
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
  await act(async () =>
    radice.render(
      <ComandiContesto.Provider value={COMANDI}>
        <Contesto.Provider value={{ playlist: [] } as unknown as Libreria}>
          <MenuBrano brano={BRANO} apertura="pulsante" onApertura={() => {}} />
        </Contesto.Provider>
      </ComandiContesto.Provider>,
    ),
  )
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
})

const voci = () => Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]'), (v) => v.textContent)
const voce = (nome: string) =>
  Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === nome)

describe('MenuBrano: la coda', () => {
  it('«Riproduci dopo» sta in cima, accanto a «Metti in coda»', () => {
    expect(voci().slice(0, 2)).toEqual(['Riproduci dopo', 'Metti in coda'])
  })

  it('«Riproduci dopo» chiede di suonare il brano subito dopo quello in corso', async () => {
    await act(async () => voce('Riproduci dopo')?.click())

    expect(azione).toHaveBeenCalledExactlyOnceWith('riproduci-dopo', { id: 'a' })
  })

  it('«Metti in coda» lo mette in fondo, come prima', async () => {
    await act(async () => voce('Metti in coda')?.click())

    expect(azione).toHaveBeenCalledExactlyOnceWith('accoda', { id: 'a' })
  })
})
