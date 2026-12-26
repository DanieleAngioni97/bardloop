// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Brano, Playlist } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { leggiRecenti } from '../../lib/playlist-recenti'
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
const avviso = vi.fn()
const vai = vi.fn()
const COMANDI: Comandi = {
  azione,
  vai,
  apriScheda: () => {},
  avviso,
  branoCorrente: null,
  suona: false,
  ascolto: { brano: null, sezione: null, inAttesa: null, passaggio: null },
}

let contenitore: HTMLDivElement
let radice: Root

beforeEach(async () => {
  azione.mockClear()
  avviso.mockClear()
  vai.mockClear()
  localStorage.clear()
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

describe('MenuBrano: «Aggiungi alla playlist»', () => {
  const salvaPlaylist = vi.fn(async (_p: Playlist) => {})
  const NUOVA: Playlist = { id: 'nuova', nome: 'Playlist 4', brani: ['a'] }
  const creaPlaylist = vi.fn(async (_nome: string, _brani?: string[]) => NUOVA)
  const onApertura = vi.fn()
  const PIENA: Playlist = { id: 'p1', nome: 'Piena', brani: ['x', 'a'] }
  const VUOTA: Playlist = { id: 'p2', nome: 'Vuota', brani: ['x'] }
  const TERZA: Playlist = { id: 'p3', nome: 'Terza', brani: [] }
  const QUARTA: Playlist = { id: 'p4', nome: 'Quarta', brani: [] }

  const monta = async (props: Partial<React.ComponentProps<typeof MenuBrano>> = {}, playlist = [PIENA, VUOTA, TERZA, QUARTA]) =>
    act(async () =>
      radice.render(
        <ComandiContesto.Provider value={COMANDI}>
          <Contesto.Provider value={{ playlist, salvaPlaylist, creaPlaylist } as unknown as Libreria}>
            <MenuBrano brano={BRANO} apertura="pulsante" onApertura={onApertura} {...props} />
          </Contesto.Provider>
        </ComandiContesto.Provider>,
      ),
    )

  const voceSotto = () => voce('Aggiungi alla playlist')!
  const sotto = () => contenitore.querySelector<HTMLElement>('[role="menu"] [role="menu"]')
  const vociSotto = () =>
    Array.from(sotto()?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? [], (v) => v.textContent ?? '')
  const vocePiu = (nome: string) =>
    Array.from(sotto()?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? []).find((v) =>
      v.textContent?.startsWith(nome),
    )!
  const tasto = (el: Element, key: string) =>
    act(async () => {
      el.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
    })

  beforeEach(async () => {
    salvaPlaylist.mockClear()
    creaPlaylist.mockClear()
    onApertura.mockClear()
    await monta()
  })

  it('al posto dell’elenco piatto c’è una sola voce con un sottomenu', () => {
    expect(voci()).not.toContain('Aggiungi a playlist')
    expect(voci()).not.toContain('Nuova playlist con questo brano')
    expect(voci()).not.toContain('Vuota')
    const v = voceSotto()
    expect(v.getAttribute('aria-haspopup')).toBe('menu')
    expect(v.getAttribute('aria-expanded')).toBe('false')
    expect(sotto()).toBeNull()
  })

  it('il clic sulla voce apre il sottomenu, un menu annidato con la sua etichetta', async () => {
    await act(async () => voceSotto().click())

    expect(voceSotto().getAttribute('aria-expanded')).toBe('true')
    expect(sotto()?.getAttribute('aria-label')).toBe('Aggiungi alla playlist')
    expect(onApertura).not.toHaveBeenCalled()
  })

  it('il passaggio del mouse sulla voce apre il sottomenu', async () => {
    await act(async () => {
      voceSotto().dispatchEvent(new MouseEvent('mouseover', { bubbles: true }))
    })

    expect(sotto()).not.toBeNull()
  })

  it('resta aperto quando il mouse passa sulle altre voci per raggiungerlo', async () => {
    // spostato in alto vicino al bordo della finestra, il sottomenu si raggiunge passando sopra altre voci
    await act(async () => voceSotto().click())
    await act(async () => {
      voce('Metti in coda')!.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }))
    })

    expect(sotto()).not.toBeNull()
  })

  it('Esc lo chiude', async () => {
    await act(async () => voceSotto().click())
    await tasto(vocePiu('+Crea'), 'Escape')

    expect(sotto()).toBeNull()
  })

  it('«Crea una nuova playlist» sta in cima e crea la playlist con il brano, poi ci va', async () => {
    await act(async () => voceSotto().click())
    expect(vociSotto()[0]).toBe('+Crea una nuova playlist')

    await act(async () => vocePiu('+Crea').click())

    expect(creaPlaylist).toHaveBeenCalledExactlyOnceWith('Playlist 5', ['a'])
    expect(vai).toHaveBeenCalledExactlyOnceWith({ tipo: 'playlist', id: 'nuova' })
    expect(leggiRecenti()).toEqual(['nuova'])
    expect(onApertura).toHaveBeenCalledWith(null)
  })

  it('senza playlist recenti ci sono solo «Tutte le playlist», nell’ordine della barra laterale', async () => {
    await act(async () => voceSotto().click())

    const gruppi = Array.from(sotto()!.querySelectorAll('[role="group"]'), (g) => g.getAttribute('aria-label'))
    expect(gruppi).toEqual(['Tutte le playlist'])
    expect(vociSotto().slice(1).map((t) => t.replace('Già presente', ''))).toEqual(['Piena', 'Vuota', 'Terza', 'Quarta'])
  })

  it('«Usate di recente» viene prima, in ordine di uso, e le altre restano sotto senza ripetersi', async () => {
    localStorage.setItem('lettore.playlistRecenti', JSON.stringify(['p4', 'p2']))
    await act(async () => voceSotto().click())

    const gruppi = Array.from(sotto()!.querySelectorAll('[role="group"]'), (g) => g.getAttribute('aria-label'))
    expect(gruppi).toEqual(['Usate di recente', 'Tutte le playlist'])
    expect(vociSotto().slice(1).map((t) => t.replace('Già presente', ''))).toEqual(['Quarta', 'Vuota', 'Piena', 'Terza'])
  })

  it('una playlist a cui si è appena aggiunto un brano passa in cima alle recenti', async () => {
    await act(async () => voceSotto().click())
    await act(async () => vocePiu('Terza').click())
    expect(salvaPlaylist).toHaveBeenCalledExactlyOnceWith({ ...TERZA, brani: ['a'] })
    expect(avviso).toHaveBeenCalledExactlyOnceWith('Aggiunto a Terza')
    expect(onApertura).toHaveBeenCalledWith(null)

    // il menu si riapre da zero
    await monta({ apertura: null })
    await monta({ apertura: 'pulsante' })
    await act(async () => voceSotto().click())

    expect(vociSotto()[1]).toBe('Terza')
    expect(sotto()!.querySelector('[role="group"]')?.getAttribute('aria-label')).toBe('Usate di recente')
  })

  it('le playlist che hanno già il brano sono spente e lo dicono: il clic non fa niente', async () => {
    await act(async () => voceSotto().click())

    const piena = vocePiu('Piena')
    expect(piena.getAttribute('aria-disabled')).toBe('true')
    expect(piena.textContent).toContain('Già presente')
    expect(vocePiu('Vuota').getAttribute('aria-disabled')).toBeNull()

    await act(async () => piena.click())

    expect(salvaPlaylist).not.toHaveBeenCalled()
    expect(onApertura).not.toHaveBeenCalled()
    expect(sotto()).not.toBeNull()
  })

  it('la playlist in cui si guarda il brano non è tra le scelte', async () => {
    await monta({ daPlaylist: { playlist: VUOTA, posizione: 0 } })
    await act(async () => voceSotto().click())

    expect(vociSotto().some((t) => t.startsWith('Vuota'))).toBe(false)
    expect(vociSotto().length).toBe(4)
  })

  it('→ sulla voce apre il sottomenu e porta il fuoco sulla prima scelta', async () => {
    voceSotto().focus()
    await tasto(voceSotto(), 'ArrowRight')

    expect(sotto()).not.toBeNull()
    expect(document.activeElement).toBe(vocePiu('+Crea'))
  })

  it('nel sottomenu ↑ ↓ Home Fine muovono il fuoco tra le sue scelte, senza uscirne', async () => {
    voceSotto().focus()
    await tasto(voceSotto(), 'ArrowRight')

    await tasto(document.activeElement!, 'ArrowDown')
    expect(document.activeElement).toBe(vocePiu('Piena'))
    await tasto(document.activeElement!, 'End')
    expect(document.activeElement).toBe(vocePiu('Quarta'))
    await tasto(document.activeElement!, 'ArrowDown')
    expect(document.activeElement).toBe(vocePiu('+Crea'))
    await tasto(document.activeElement!, 'ArrowUp')
    expect(document.activeElement).toBe(vocePiu('Quarta'))
    await tasto(document.activeElement!, 'Home')
    expect(document.activeElement).toBe(vocePiu('+Crea'))
  })

  it('← chiude il sottomenu e il fuoco torna sulla voce', async () => {
    voceSotto().focus()
    await tasto(voceSotto(), 'ArrowRight')
    await tasto(document.activeElement!, 'ArrowLeft')

    expect(sotto()).toBeNull()
    expect(document.activeElement).toBe(voceSotto())
    expect(voceSotto().getAttribute('aria-expanded')).toBe('false')
  })

  it('Esc chiude solo il sottomenu e torna alla voce; un secondo Esc chiude il menu', async () => {
    voceSotto().focus()
    await tasto(voceSotto(), 'ArrowRight')
    await tasto(document.activeElement!, 'Escape')

    expect(sotto()).toBeNull()
    expect(document.activeElement).toBe(voceSotto())
    expect(onApertura).not.toHaveBeenCalled()

    await tasto(voceSotto(), 'Escape')
    expect(onApertura).toHaveBeenCalledWith(null)
  })

  it('↓ sulla voce con il sottomenu aperto dal mouse passa alla voce dopo, non entra nel sottomenu', async () => {
    await act(async () => {
      voceSotto().dispatchEvent(new MouseEvent('mouseover', { bubbles: true }))
    })
    voceSotto().focus()
    await tasto(voceSotto(), 'ArrowDown')

    expect(sotto()!.contains(document.activeElement)).toBe(false)
    expect(document.activeElement?.getAttribute('role')).toBe('menuitem')
  })

  it('Invio sulla voce apre il sottomenu e il fuoco va alla prima scelta', async () => {
    voceSotto().focus()
    await act(async () => voceSotto().click())

    expect(document.activeElement).toBe(vocePiu('+Crea'))
  })
})
