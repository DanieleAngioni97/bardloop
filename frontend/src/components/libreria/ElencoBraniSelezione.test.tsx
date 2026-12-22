// @vitest-environment jsdom
import { act, useState } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Brano, Playlist } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { chiudiConEsc } from '../../lib/chiusuraEsc'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { ElencoBrani } from './ElencoBrani'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const ALTEZZA_RIGA = 40
const SULLA_BARRA = 5

const brano = (id: string): Brano => ({
  id,
  percorso: `${id}.mp3`,
  titolo: id.toUpperCase(),
  artista: 'Artista',
  album: 'Album',
  durata_s: 200,
  ha_scheda: false,
  sezioni: [],
  preferito: false,
  album_id: 'album',
})

const avviso = vi.fn()
const azione = vi.fn()
const COMANDI: Comandi = {
  azione,
  vai: () => {},
  apriScheda: () => {},
  avviso,
  branoCorrente: null,
  suona: false,
  ascolto: { brano: null, sezione: null, inAttesa: null, passaggio: null },
}

const salvate: Playlist[] = []
const TUTTI = ['a', 'b', 'c', 'd', 'e']

type Props = {
  /** Mostra la playlist «Mia» (p1) invece dell'elenco della libreria. */
  inPlaylist?: boolean
  inModifica?: boolean
  brani?: string[]
}

/** Una libreria con la playlist p1 («Mia», aperta se `inPlaylist`) e p2 («Altra», vuota, sulla barra). */
function Banco({ inPlaylist = false, inModifica = false, brani = TUTTI }: Props) {
  const [lista, setLista] = useState<Playlist[]>([
    { id: 'p1', nome: 'Mia', brani },
    { id: 'p2', nome: 'Altra', brani: [] },
  ])
  const libreria = {
    brani: TUTTI.map(brano),
    perId: new Map(TUTTI.map((id) => [id, brano(id)])),
    playlist: lista,
    preferiti: [],
    alternaPreferito: async () => {},
    creaPlaylist: async () => lista[0],
    salvaPlaylist: async (nuova: Playlist) => {
      salvate.push(nuova)
      setLista((l) => l.map((p) => (p.id === nuova.id ? nuova : p)))
    },
  } as unknown as Libreria
  const aperta = inPlaylist ? lista[0] : undefined
  return (
    <ComandiContesto.Provider value={COMANDI}>
      <Contesto.Provider value={libreria}>
        <div id="barra" data-playlist-id="p2" />
        <button id="fuori">fuori</button>
        <ElencoBrani
          brani={(aperta ? aperta.brani : brani).map(brano)}
          conAlbum
          playlist={aperta}
          vista={inPlaylist ? 'playlist:p1' : 'brani'}
          inModifica={inModifica}
        />
      </Contesto.Provider>
    </ComandiContesto.Provider>
  )
}

let contenitore: HTMLDivElement
let radice: Root
let sotto: Element | null = null

async function mostra(banco: React.ReactElement) {
  await act(async () => radice.render(banco))
}

const righe = () => Array.from(contenitore.querySelectorAll<HTMLElement>('.elenco-brani .riga:not(.testa)'))
const ordine = () => righe().map((r) => r.querySelector('.titolo-nome')?.textContent)
/** I titoli delle righe selezionate, letti da aria-selected. */
const selezionate = () => righe().filter((r) => r.getAttribute('aria-selected') === 'true').map((r) => r.querySelector('.titolo-nome')?.textContent)
const cella = (i: number) => righe()[i].querySelector<HTMLElement>('.titolo-cella')!
const clic = async (i: number, extra: MouseEventInit = {}) =>
  act(async () => {
    cella(i).dispatchEvent(new MouseEvent('click', { bubbles: true, button: 0, ...extra }))
  })
const contesto = async (i: number) =>
  act(async () => {
    cella(i).dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 30, clientY: 30 }))
  })
const voce = (testo: string) =>
  Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === testo)

function puntatore(tipo: string, y: number, x = 10) {
  return new PointerEvent(tipo, { bubbles: true, clientX: x, clientY: y, button: 0, isPrimary: true, pointerType: 'mouse' })
}

/** Preme sulla riga, la porta ai punti `via` ([x, y]; x = SULLA_BARRA vuol dire sulla barra) e rilascia sull'ultimo. */
async function trascina(riga: HTMLElement, daY: number, via: [number, number][], rilascia = true) {
  await act(async () => {
    riga.dispatchEvent(puntatore('pointerdown', daY))
  })
  for (const [x, y] of via) {
    await act(async () => {
      window.dispatchEvent(puntatore('pointermove', y, x))
    })
  }
  if (rilascia) {
    const [x, y] = via[via.length - 1]
    await act(async () => {
      window.dispatchEvent(puntatore('pointerup', y, x))
    })
  }
}

beforeEach(() => {
  localStorage.clear()
  salvate.length = 0
  sotto = null
  avviso.mockClear()
  azione.mockClear()
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const i = this.classList.contains('riga') ? righe().indexOf(this) : -1
    const top = i * ALTEZZA_RIGA
    return { x: 0, y: top, left: 0, right: 400, top, bottom: top + ALTEZZA_RIGA, width: 400, height: ALTEZZA_RIGA, toJSON: () => ({}) }
  })
  document.elementFromPoint = (x: number) => (x === SULLA_BARRA ? sotto : null)
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
  document.body.classList.remove('trascina')
  vi.restoreAllMocks()
  delete (document as { elementFromPoint?: unknown }).elementFromPoint
})

describe('selezionare le righe', () => {
  it('un clic seleziona solo quella riga, un altro clic sposta la selezione', async () => {
    await mostra(<Banco />)
    expect(selezionate()).toEqual([])
    await clic(1)
    expect(selezionate()).toEqual(['B'])
    await clic(3)
    expect(selezionate()).toEqual(['D'])
    expect(righe()[3].classList.contains('selezionata')).toBe(true)
    expect(righe()[1].classList.contains('selezionata')).toBe(false)
  })

  it('Cmd+clic aggiunge e toglie, anche con Ctrl (Windows)', async () => {
    await mostra(<Banco />)
    await clic(0)
    await clic(2, { metaKey: true })
    expect(selezionate()).toEqual(['A', 'C'])
    await clic(4, { ctrlKey: true })
    expect(selezionate()).toEqual(['A', 'C', 'E'])
    await clic(2, { metaKey: true })
    expect(selezionate()).toEqual(['A', 'E'])
  })

  it('Maiusc+clic seleziona l’intervallo dall’ultima ancora', async () => {
    await mostra(<Banco />)
    await clic(1)
    await clic(3, { shiftKey: true })
    expect(selezionate()).toEqual(['B', 'C', 'D'])
    await clic(0, { shiftKey: true })
    expect(selezionate()).toEqual(['A', 'B'])
  })

  it('un clic sul cuore o sull’artista non cambia la selezione', async () => {
    await mostra(<Banco />)
    await clic(1)
    await act(async () => {
      righe()[3].querySelector<HTMLElement>('.cuore')!.click()
      righe()[3].querySelector<HTMLElement>('.artista')!.click()
    })
    expect(selezionate()).toEqual(['B'])
  })

  it('il doppio clic suona da quella riga, come prima', async () => {
    await mostra(<Banco />)
    await clic(2)
    await act(async () => {
      cella(2).dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))
    })
    expect(azione).toHaveBeenCalledWith('suona-coda', { ids: TUTTI, indice: 2 })
    expect(selezionate()).toEqual(['C'])
  })

  it('Esc svuota la selezione; senza selezione Esc non è preso', async () => {
    await mostra(<Banco />)
    expect(chiudiConEsc()).toBe(false)
    await clic(0)
    await clic(2, { metaKey: true })
    await act(async () => {
      expect(chiudiConEsc()).toBe(true)
    })
    expect(selezionate()).toEqual([])
    expect(chiudiConEsc()).toBe(false)
  })

  it('un clic fuori dall’elenco svuota la selezione, uno dentro no', async () => {
    await mostra(<Banco />)
    await clic(0)
    await clic(1, { metaKey: true })
    await act(async () => {
      cella(3).dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    })
    expect(selezionate()).toEqual(['A', 'B'])
    await act(async () => {
      contenitore.querySelector('#fuori')!.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    })
    expect(selezionate()).toEqual([])
  })

  it('cambiando l’ordine dell’elenco la selezione si azzera', async () => {
    await mostra(<Banco />)
    await clic(1)
    const titolo = () => contenitore.querySelector<HTMLElement>('.testa button[data-colonna="titolo"]')!
    await act(async () => titolo().click())
    await act(async () => titolo().click())
    expect(ordine()).toEqual(['E', 'D', 'C', 'B', 'A'])
    expect(selezionate()).toEqual([])
  })

  it('con lo stesso brano più volte seleziona la riga cliccata, non le sue copie', async () => {
    await mostra(<Banco brani={['a', 'b', 'a']} />)
    await clic(2)
    expect(righe().map((r) => r.getAttribute('aria-selected'))).toEqual(['false', 'false', 'true'])
  })
})

describe('menu su più righe', () => {
  const apri = async (i: number) => {
    await contesto(i)
  }

  it('il tasto destro su una riga selezionata agisce su tutte: «Metti in coda» le accoda nell’ordine dell’elenco', async () => {
    await mostra(<Banco />)
    await clic(3)
    await clic(1, { metaKey: true })
    await apri(3)
    await act(async () => voce('Metti in coda')!.click())
    expect(azione.mock.calls).toEqual([
      ['accoda', { id: 'b' }],
      ['accoda', { id: 'd' }],
    ])
    expect(selezionate()).toEqual(['B', 'D'])
  })

  it('«Riproduci dopo» le mette dopo il brano che suona nell’ordine dell’elenco', async () => {
    await mostra(<Banco />)
    await clic(0)
    await clic(2, { metaKey: true })
    await clic(4, { metaKey: true })
    await apri(2)
    await act(async () => voce('Riproduci dopo')!.click())
    // ogni «dopo» si mette subito dopo il brano che suona: per avere A, C, E nell'ordine si danno al contrario
    expect(azione.mock.calls).toEqual([
      ['riproduci-dopo', { id: 'e' }],
      ['riproduci-dopo', { id: 'c' }],
      ['riproduci-dopo', { id: 'a' }],
    ])
  })

  /** Apre il sottomenu «Aggiungi alla playlist» della tendina aperta e sceglie la playlist per nome. */
  const aggiungiAlla = async (nome: string) => {
    await act(async () => voce('Aggiungi alla playlist')!.click())
    const sotto = contenitore.querySelector<HTMLElement>('[role="menu"] [role="menu"]')!
    const scelta = Array.from(sotto.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) =>
      v.textContent?.startsWith(nome),
    )!
    await act(async () => scelta.click())
  }

  it('«Aggiungi alla playlist» le aggiunge tutte, in fondo e in ordine', async () => {
    await mostra(<Banco />)
    await clic(4)
    await clic(0, { metaKey: true })
    await clic(2, { metaKey: true })
    await apri(0)
    await aggiungiAlla('Altra')
    expect(salvate).toEqual([{ id: 'p2', nome: 'Altra', brani: ['a', 'c', 'e'] }])
    expect(avviso).toHaveBeenCalledWith('3 aggiunti a Altra')
  })

  it('le righe già nella playlist si saltano, anche per un gruppo', async () => {
    await mostra(<Banco />)
    await clic(0)
    await clic(1, { metaKey: true })
    await apri(0)
    await aggiungiAlla('Altra')
    await clic(1)
    await clic(2, { metaKey: true })
    await apri(1)
    await aggiungiAlla('Altra')
    expect(salvate.at(-1)).toEqual({ id: 'p2', nome: 'Altra', brani: ['a', 'b', 'c'] })
    expect(avviso).toHaveBeenLastCalledWith('Aggiunto a Altra, 1 era già presente')
    await clic(0)
    await clic(1, { metaKey: true })
    await apri(0)
    await act(async () => voce('Aggiungi alla playlist')!.click())
    const altra = Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menu"] [role="menu"] [role="menuitem"]')).find(
      (v) => v.textContent?.startsWith('Altra'),
    )!
    // la playlist ha già tutte e due: la voce è spenta e non salva niente
    expect(altra.getAttribute('aria-disabled')).toBe('true')
    await act(async () => altra.click())
    expect(salvate).toHaveLength(2)
  })

  it('le voci che valgono per un solo brano non ci sono', async () => {
    await mostra(<Banco />)
    await clic(0)
    await clic(1, { metaKey: true })
    await apri(1)
    expect(voce('Crea scheda adaptive')).toBeUndefined()
    expect(voce('Metti in coda')).toBeDefined()
    expect(contenitore.querySelector('[role="menu"]')?.getAttribute('aria-label')).toBe('Altre azioni per 2 brani')
  })

  it('«Togli da questa playlist» toglie tutte le righe selezionate', async () => {
    await mostra(<Banco inPlaylist />)
    await clic(1)
    await clic(3, { metaKey: true })
    await apri(1)
    await act(async () => voce('Togli da questa playlist')!.click())
    expect(salvate).toEqual([{ id: 'p1', nome: 'Mia', brani: ['a', 'c', 'e'] }])
  })

  it('il tasto destro su una riga non selezionata la seleziona da sola e agisce solo su di lei', async () => {
    await mostra(<Banco />)
    await clic(0)
    await clic(1, { metaKey: true })
    await apri(3)
    expect(selezionate()).toEqual(['D'])
    await act(async () => voce('Metti in coda')!.click())
    expect(azione.mock.calls).toEqual([['accoda', { id: 'd' }]])
  })

  it('con una sola riga selezionata il menu resta quello di sempre', async () => {
    await mostra(<Banco />)
    await clic(2)
    await apri(2)
    expect(contenitore.querySelector('[role="menu"]')?.getAttribute('aria-label')).toBe('Altre azioni per C')
    expect(voce('Crea scheda adaptive')).toBeDefined()
  })
})

describe('trascinare le righe selezionate', () => {
  const sullaBarra = (): [number, number][] => [
    [SULLA_BARRA, 30],
    [SULLA_BARRA, 31],
  ]

  it('trascinare una riga selezionata sulla playlist della barra le aggiunge tutte, nell’ordine dell’elenco', async () => {
    await mostra(<Banco />)
    await clic(3)
    await clic(1, { metaKey: true })
    await clic(2, { metaKey: true })
    sotto = contenitore.querySelector('#barra')
    await trascina(righe()[3], 140, sullaBarra())
    expect(salvate).toEqual([{ id: 'p2', nome: 'Altra', brani: ['b', 'c', 'd'] }])
  })

  it('durante il trascinamento tutte le righe selezionate sono attenuate e il fantasma dice quante sono', async () => {
    await mostra(<Banco />)
    await clic(0)
    await clic(2, { metaKey: true })
    sotto = contenitore.querySelector('#barra')
    await trascina(righe()[2], 100, sullaBarra(), false)
    expect(righe().map((r) => r.classList.contains('trascinata'))).toEqual([true, false, true, false, false])
    expect(contenitore.querySelector('.fantasma-riga')?.textContent).toBe('2 brani')
    await act(async () => {
      window.dispatchEvent(puntatore('pointerup', 31, SULLA_BARRA))
    })
  })

  it('trascinare una riga non selezionata porta solo lei, e lascia la selezione com’è', async () => {
    await mostra(<Banco />)
    await clic(0)
    await clic(1, { metaKey: true })
    sotto = contenitore.querySelector('#barra')
    await trascina(righe()[4], 180, sullaBarra())
    expect(salvate).toEqual([{ id: 'p2', nome: 'Altra', brani: ['e'] }])
    expect(selezionate()).toEqual(['A', 'B'])
  })

  it('un trascinamento non cambia la selezione quando il browser manda il clic a fine gesto', async () => {
    await mostra(<Banco />)
    await clic(0)
    await clic(2, { metaKey: true })
    sotto = contenitore.querySelector('#barra')
    await trascina(righe()[2], 100, sullaBarra())
    await act(async () => {
      cella(2).dispatchEvent(new MouseEvent('click', { bubbles: true, button: 0 }))
    })
    expect(selezionate()).toEqual(['A', 'C'])
  })

  it('in Modifica, trascinare una riga del gruppo sposta il gruppo intero mantenendo l’ordine relativo', async () => {
    await mostra(<Banco inPlaylist inModifica />)
    await clic(0)
    await clic(2, { metaKey: true })
    await trascina(righe()[0], 20, [[10, 60], [10, 120], [10, 190]])
    expect(salvate).toEqual([{ id: 'p1', nome: 'Mia', brani: ['b', 'd', 'e', 'a', 'c'] }])
    expect(ordine()).toEqual(['B', 'D', 'E', 'A', 'C'])
    // la selezione segue le righe spostate
    expect(selezionate()).toEqual(['A', 'C'])
  })

  it('in Modifica, il gruppo lasciato dov’è non salva niente', async () => {
    await mostra(<Banco inPlaylist inModifica />)
    await clic(1)
    await clic(2, { metaKey: true })
    await trascina(righe()[1], 60, [[10, 70], [10, 100]])
    expect(salvate).toEqual([])
  })

  it('in Modifica, trascinare una riga fuori dal gruppo sposta solo lei', async () => {
    await mostra(<Banco inPlaylist inModifica />)
    await clic(0)
    await clic(1, { metaKey: true })
    await trascina(righe()[4], 180, [[10, 100], [10, 10]])
    expect(salvate).toEqual([{ id: 'p1', nome: 'Mia', brani: ['e', 'a', 'b', 'c', 'd'] }])
  })
})
