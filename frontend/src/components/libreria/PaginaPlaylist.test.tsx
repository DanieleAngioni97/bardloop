// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Playlist } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { chiudiConEsc, pannelloAperto } from '../../lib/chiusuraEsc'
import { PaginaPlaylist } from './Pagine'

vi.mock('./ElencoBrani', () => ({
  ElencoBrani: ({ inModifica }: { inModifica?: boolean }) => <div data-testid="elenco" data-in-modifica={String(inModifica)} />,
}))
vi.mock('./Copertina', () => ({ Mosaico: () => null, Copertina: () => null }))

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const PLAYLIST = { id: 'p1', nome: 'Serata', brani: [] } as unknown as Playlist

const vai = vi.fn()
const COMANDI = { vai, avviso: vi.fn(), azione: vi.fn() } as unknown as Comandi
const eliminaPlaylist = vi.fn()

let contenitore: HTMLDivElement
let radice: Root

beforeEach(async () => {
  vai.mockClear()
  eliminaPlaylist.mockReset().mockResolvedValue(undefined)
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
  await act(async () =>
    radice.render(
      <ComandiContesto.Provider value={COMANDI}>
        <Contesto.Provider
          value={{ playlist: [PLAYLIST], perId: new Map(), eliminaPlaylist, salvaPlaylist: vi.fn() } as unknown as Libreria}
        >
          <PaginaPlaylist id="p1" />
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

const pulsanti = () => Array.from(contenitore.querySelectorAll<HTMLButtonElement>('button'))
const altreAzioni = () => contenitore.querySelector<HTMLButtonElement>('button[aria-label="Altre azioni per Serata"]')

describe('PaginaPlaylist: eliminare passa dal menu', () => {
  it("l'intestazione non ha il pulsante rosso «Elimina playlist»", () => {
    expect(pulsanti().some((b) => b.textContent === 'Elimina playlist')).toBe(false)
  })

  it('il pulsante «⋯» apre il menu con Rinomina ed Elimina', async () => {
    expect(altreAzioni()).not.toBeNull()
    await act(async () => altreAzioni()!.click())
    const voci = Array.from(contenitore.querySelectorAll('[role="menuitem"]'), (v) => v.textContent)
    expect(voci).toEqual(['Rinomina', 'Elimina'])
  })

  it('Elimina dal menu chiede conferma, elimina e porta agli album', async () => {
    const conferma = vi.spyOn(window, 'confirm').mockReturnValue(true)
    await act(async () => altreAzioni()!.click())
    const elimina = Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === 'Elimina')!
    await act(async () => elimina.click())
    expect(conferma).toHaveBeenCalledOnce()
    expect(eliminaPlaylist).toHaveBeenCalledWith('p1')
    expect(vai).toHaveBeenCalledWith({ tipo: 'album' })
  })

  it('Rinomina dal menu apre il campo del nome', async () => {
    await act(async () => altreAzioni()!.click())
    const rinomina = Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === 'Rinomina')!
    await act(async () => rinomina.click())
    expect(contenitore.querySelector('input')).not.toBeNull()
  })
})

const pulsante = (testo: string) => pulsanti().find((b) => b.textContent === testo)
const elenco = () => contenitore.querySelector<HTMLElement>('[data-testid="elenco"]')!
const modifica = async () => act(async () => pulsante('Modifica')!.click())

describe('PaginaPlaylist: «Modifica» sblocca il riordino', () => {
  it('di partenza ha «Modifica», non «Rinomina» né «Fine», e l\'elenco non è in modifica', () => {
    expect(pulsante('Modifica')).toBeDefined()
    expect(pulsante('Rinomina')).toBeUndefined()
    expect(pulsante('Fine')).toBeUndefined()
    expect(elenco().dataset.inModifica).toBe('false')
  })

  it('«Modifica» mette l\'elenco in modifica e al suo posto compaiono «Rinomina» e «Fine»', async () => {
    await modifica()
    expect(elenco().dataset.inModifica).toBe('true')
    expect(pulsante('Modifica')).toBeUndefined()
    expect(pulsante('Rinomina')).toBeDefined()
    expect(pulsante('Fine')).toBeDefined()
  })

  it('«Fine» esce dalla modifica', async () => {
    await modifica()
    await act(async () => pulsante('Fine')!.click())
    expect(elenco().dataset.inModifica).toBe('false')
    expect(pulsante('Modifica')).toBeDefined()
  })

  it('«Rinomina» dentro la modifica apre il campo del nome e resta in modifica', async () => {
    await modifica()
    await act(async () => pulsante('Rinomina')!.click())
    expect(contenitore.querySelector('input')).not.toBeNull()
    expect(elenco().dataset.inModifica).toBe('true')
  })

  it('la voce Rinomina del menu «⋯» apre il campo anche fuori dalla modifica, senza entrarci', async () => {
    await act(async () => altreAzioni()!.click())
    const rinomina = Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === 'Rinomina')!
    await act(async () => rinomina.click())
    expect(contenitore.querySelector('input')).not.toBeNull()
    expect(elenco().dataset.inModifica).toBe('false')
  })

  it('Esc esce dalla modifica, senza bloccare i tasti dei riquadri', async () => {
    await modifica()
    expect(pannelloAperto()).toBe(false)
    expect(chiudiConEsc()).toBe(true)
    await act(async () => {})
    expect(elenco().dataset.inModifica).toBe('false')
    expect(chiudiConEsc()).toBe(false)
  })

  it('fuori dalla modifica Esc non è preso dalla pagina', () => {
    expect(chiudiConEsc()).toBe(false)
  })

  it('con il campo del nome aperto Esc non esce dalla modifica: annulla solo la rinomina', async () => {
    await modifica()
    await act(async () => pulsante('Rinomina')!.click())
    chiudiConEsc()
    await act(async () => {})
    expect(elenco().dataset.inModifica).toBe('true')
  })

  it('con un menu aperto Esc non esce dalla modifica', async () => {
    await modifica()
    await act(async () => altreAzioni()!.click())
    expect(contenitore.querySelector('[role="menu"]')).not.toBeNull()
    chiudiConEsc()
    await act(async () => {})
    expect(elenco().dataset.inModifica).toBe('true')
  })

  it('uscito dalla modifica la pagina non prende più Esc', async () => {
    await modifica()
    await act(async () => pulsante('Fine')!.click())
    expect(chiudiConEsc()).toBe(false)
  })

  it('lasciare la pagina esce dalla modifica: Esc torna libero', async () => {
    await modifica()
    await act(async () => radice.render(<div />))
    expect(chiudiConEsc()).toBe(false)
  })

  it('passare a un\'altra playlist esce dalla modifica', async () => {
    const altra = { id: 'p2', nome: 'Notte', brani: [] } as unknown as Playlist
    const mostra = (id: string) =>
      act(async () =>
        radice.render(
          <ComandiContesto.Provider value={COMANDI}>
            <Contesto.Provider
              value={{ playlist: [PLAYLIST, altra], perId: new Map(), eliminaPlaylist, salvaPlaylist: vi.fn() } as unknown as Libreria}
            >
              <PaginaPlaylist id={id} />
            </Contesto.Provider>
          </ComandiContesto.Provider>,
        ),
      )
    await mostra('p1')
    await modifica()
    await mostra('p2')
    expect(elenco().dataset.inModifica).toBe('false')
    expect(pulsante('Modifica')).toBeDefined()
  })
})
