// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Brano, Playlist } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { PaginaPlaylistTutte } from './Pagine'

vi.mock('./Copertina', () => ({
  Mosaico: ({ ids }: { ids: string[] }) => <div data-testid="mosaico" data-ids={ids.join(',')} />,
  Copertina: ({ id }: { id: string | null }) => <div data-testid="segnaposto" data-id={String(id)} />,
}))

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const brano = (id: string, album_id: string) => ({ id, album_id }) as unknown as Brano
const BRANI = [brano('b1', 'a1'), brano('b2', 'a2'), brano('b3', 'a3'), brano('b4', 'a4')]
const SERATA = { id: 'p1', nome: 'Serata', brani: ['b1', 'b2', 'b3', 'b4'] } as Playlist
const VUOTA = { id: 'p2', nome: 'Da riempire', brani: [] } as Playlist

const vai = vi.fn()
const azione = vi.fn()
const avviso = vi.fn()
const COMANDI = { vai, avviso, azione } as unknown as Comandi
const eliminaPlaylist = vi.fn()
const salvaPlaylist = vi.fn()
const creaPlaylist = vi.fn()

let contenitore: HTMLDivElement
let radice: Root

async function monta(playlist: Playlist[]) {
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
  await act(async () =>
    radice.render(
      <ComandiContesto.Provider value={COMANDI}>
        <Contesto.Provider
          value={
            {
              playlist,
              perId: new Map(BRANI.map((b) => [b.id, b])),
              caricata: true,
              eliminaPlaylist,
              salvaPlaylist,
              creaPlaylist,
            } as unknown as Libreria
          }
        >
          <PaginaPlaylistTutte />
        </Contesto.Provider>
      </ComandiContesto.Provider>,
    ),
  )
}

beforeEach(() => {
  for (const f of [vai, azione, avviso, eliminaPlaylist, salvaPlaylist, creaPlaylist]) f.mockReset()
  eliminaPlaylist.mockResolvedValue(undefined)
  salvaPlaylist.mockResolvedValue(undefined)
})

afterEach(async () => {
  vi.restoreAllMocks()
  await act(async () => radice.unmount())
  contenitore.remove()
})

const schede = () => Array.from(contenitore.querySelectorAll<HTMLElement>('li.scheda-album'))

describe('PaginaPlaylistTutte: la griglia', () => {
  beforeEach(() => monta([SERATA, VUOTA]))

  it('mostra una scheda per playlist, nell\'ordine della barra, con nome e numero di brani', () => {
    expect(schede().map((s) => s.querySelector('.nome')?.textContent)).toEqual(['Serata', 'Da riempire'])
    expect(schede().map((s) => s.querySelector('.sotto')?.textContent)).toEqual(['4 brani', '0 brani'])
  })

  it('la copertina è il mosaico di un brano per album; la playlist vuota ha il segnaposto', () => {
    expect(schede()[0].querySelector('[data-testid="mosaico"]')?.getAttribute('data-ids')).toBe('b1,b2,b3,b4')
    expect(schede()[1].querySelector('[data-testid="segnaposto"]')?.getAttribute('data-id')).toBe('null')
  })

  it('un clic sulla scheda apre la pagina della playlist', async () => {
    await act(async () => schede()[0].querySelector<HTMLButtonElement>('button.apri')!.click())
    expect(vai).toHaveBeenCalledWith({ tipo: 'playlist', id: 'p1' })
  })

  it('il tasto play suona i brani della playlist', async () => {
    await act(async () => schede()[0].querySelector<HTMLButtonElement>('button.play-grande')!.click())
    expect(azione).toHaveBeenCalledWith('suona-coda', { ids: ['b1', 'b2', 'b3', 'b4'], indice: 0 })
  })

  it('il «⋯» apre il menu della playlist: Rinomina ed Elimina', async () => {
    await act(async () => contenitore.querySelector<HTMLButtonElement>('button[aria-label="Altre azioni per Serata"]')!.click())
    const voci = Array.from(contenitore.querySelectorAll('[role="menuitem"]'), (v) => v.textContent)
    expect(voci).toEqual(['Rinomina', 'Elimina'])
  })

  it('il tasto destro sulla scheda apre lo stesso menu', async () => {
    await act(async () => {
      schede()[1].dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 10, clientY: 10 }))
    })
    expect(contenitore.querySelector('[role="menu"][aria-label="Altre azioni per Da riempire"]')).not.toBeNull()
  })

  it('Elimina chiede conferma ed elimina la playlist', async () => {
    const conferma = vi.spyOn(window, 'confirm').mockReturnValue(true)
    await act(async () => contenitore.querySelector<HTMLButtonElement>('button[aria-label="Altre azioni per Serata"]')!.click())
    const elimina = Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === 'Elimina')!
    await act(async () => elimina.click())
    expect(conferma).toHaveBeenCalledOnce()
    expect(eliminaPlaylist).toHaveBeenCalledWith('p1')
  })

  it('Rinomina apre il campo del nome e Invio salva il nuovo nome', async () => {
    await act(async () => contenitore.querySelector<HTMLButtonElement>('button[aria-label="Altre azioni per Serata"]')!.click())
    const rinomina = Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === 'Rinomina')!
    await act(async () => rinomina.click())
    const campo = contenitore.querySelector<HTMLInputElement>('input[aria-label="Nuovo nome della playlist"]')!
    expect(campo.value).toBe('Serata')
    await act(async () => {
      const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
      set.call(campo, 'Cena')
      campo.dispatchEvent(new Event('input', { bubbles: true }))
    })
    await act(async () => campo.form!.requestSubmit())
    expect(salvaPlaylist).toHaveBeenCalledWith({ ...SERATA, nome: 'Cena' })
  })
})

describe('PaginaPlaylistTutte: nessuna playlist', () => {
  beforeEach(() => monta([]))

  it('dice che non ce ne sono e offre di crearne una', async () => {
    expect(schede()).toHaveLength(0)
    expect(contenitore.querySelector('.vuoto')?.textContent).toMatch(/Nessuna playlist/)
    creaPlaylist.mockResolvedValue({ id: 'p9', nome: 'Playlist 1', brani: [] })
    const nuova = Array.from(contenitore.querySelectorAll('button')).find((b) => b.textContent === 'Nuova playlist')!
    await act(async () => nuova.click())
    expect(creaPlaylist).toHaveBeenCalledWith('Playlist 1')
    expect(vai).toHaveBeenCalledWith({ tipo: 'playlist', id: 'p9' })
  })
})
