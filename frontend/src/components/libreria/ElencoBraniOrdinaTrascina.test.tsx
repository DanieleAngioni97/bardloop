// @vitest-environment jsdom
import { act, useState } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Brano, Playlist } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { Sidebar } from '../Sidebar'
import { ElencoBrani } from './ElencoBrani'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const ALTEZZA_RIGA = 40

const TITOLI: Record<string, Partial<Brano>> = {
  a: { titolo: 'Èco', artista: 'Bianchi', album: 'Terzo', durata_s: 100 },
  b: { titolo: 'Zeta', artista: 'álvaro', album: 'Primo', durata_s: 300 },
  c: { titolo: 'albero', artista: 'Conti', album: 'Secondo', durata_s: 200 },
}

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
  ...TITOLI[id],
})

/** L'ordine in cui i brani arrivano all'elenco (quello della libreria o della playlist). */
const NATURALE = ['Èco', 'Zeta', 'albero']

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
let rifiuta: Error | null = null

type Props = {
  playlist?: string[]
  /** La playlist che l'elenco mostra: `null` per un elenco senza playlist (libreria, album, preferiti). */
  mostra?: string | null
  vista?: string
  /** Il pulsante «Modifica» della pagina è attivo: solo allora le righe si riordinano. */
  inModifica?: boolean
}

/** Una libreria con due playlist ("Prima" p1 e "Seconda" p2) che si comporta come il provider: salvare cambia le playlist. */
function Banco({ playlist = ['a', 'b', 'c'], mostra = null, vista = 'brani', inModifica = true }: Props) {
  const [lista, setLista] = useState<Playlist[]>([
    { id: 'p1', nome: 'Prima', brani: playlist },
    { id: 'p2', nome: 'Seconda', brani: ['c'] },
  ])
  const tutti = ['a', 'b', 'c'].map(brano)
  const libreria = {
    brani: tutti,
    perId: new Map(tutti.map((b) => [b.id, b])),
    playlist: lista,
    preferiti: [],
    alternaPreferito: async () => {},
    creaPlaylist: async () => lista[0],
    salvaPlaylist: async (nuova: Playlist) => {
      if (rifiuta) throw rifiuta
      salvate.push(nuova)
      setLista((l) => l.map((p) => (p.id === nuova.id ? nuova : p)))
    },
  } as unknown as Libreria
  const aperta = lista.find((p) => p.id === mostra)
  const brani = (aperta ? aperta.brani : ['a', 'b', 'c']).map(brano)
  return (
    <ComandiContesto.Provider value={COMANDI}>
      <Contesto.Provider value={libreria}>
        <Sidebar pagina={null} inCoda={0} collegato esci={null} />
        <ElencoBrani brani={brani} conAlbum playlist={aperta} vista={vista} inModifica={inModifica} />
      </Contesto.Provider>
    </ComandiContesto.Provider>
  )
}

let contenitore: HTMLDivElement
let radice: Root

async function mostra(banco: React.ReactElement) {
  await act(async () => radice.render(banco))
}

const righe = () => Array.from(contenitore.querySelectorAll<HTMLElement>('.elenco-brani .riga:not(.testa)'))
const ordine = () => righe().map((r) => r.querySelector('.titolo-nome')?.textContent)
const intestazione = (colonna: string) =>
  contenitore.querySelector<HTMLElement>(`.elenco-brani .testa button[data-colonna="${colonna}"]`)!
const clic = async (el: HTMLElement) => act(async () => el.click())
const voceBarra = (id: string) => contenitore.querySelector<HTMLElement>(`[data-playlist-id="${id}"]`)!

function puntatore(tipo: string, y: number, x = 10) {
  return new PointerEvent(tipo, {
    bubbles: true,
    clientX: x,
    clientY: y,
    button: 0,
    isPrimary: true,
    pointerType: 'mouse',
  })
}

/** Cosa c'è sotto il puntatore a destra della finestra: la barra laterale, nei test una voce alla volta. */
let sotto: Element | null = null
const SULLA_BARRA = 5

/** Preme sulla riga, la porta ai punti `via` (x = SULLA_BARRA vuol dire sulla barra) e rilascia sull'ultimo. */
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
  rifiuta = null
  sotto = null
  avviso.mockClear()
  azione.mockClear()
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
  // jsdom non ha un layout: le righe dell'elenco stanno una sotto l'altra, alte ALTEZZA_RIGA
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const i = this.classList.contains('riga') ? righe().indexOf(this) : -1
    const top = i * ALTEZZA_RIGA
    return { x: 0, y: top, left: 0, right: 400, top, bottom: top + ALTEZZA_RIGA, width: 400, height: ALTEZZA_RIGA, toJSON: () => ({}) }
  })
  // e non sa cosa sta sotto un punto: nei test lo si dice a mano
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
  vi.unstubAllGlobals()
  delete (document as { elementFromPoint?: unknown }).elementFromPoint
})

describe('ordinamento per colonna', () => {
  it('il clic sull’intestazione ordina crescente, il secondo decrescente, il terzo torna all’ordine naturale', async () => {
    await mostra(<Banco />)
    expect(ordine()).toEqual(NATURALE)
    await clic(intestazione('titolo'))
    expect(ordine()).toEqual(['albero', 'Èco', 'Zeta'])
    await clic(intestazione('titolo'))
    expect(ordine()).toEqual(['Zeta', 'Èco', 'albero'])
    await clic(intestazione('titolo'))
    expect(ordine()).toEqual(NATURALE)
  })

  it('la freccia sta solo sull’intestazione attiva, che dichiara il verso con aria-sort', async () => {
    await mostra(<Banco />)
    const sort = (c: string) => intestazione(c).closest('[role="columnheader"]')?.getAttribute('aria-sort')
    expect(sort('titolo')).toBe('none')
    await clic(intestazione('titolo'))
    expect(sort('titolo')).toBe('ascending')
    expect(intestazione('titolo').textContent).toContain('↑')
    expect(intestazione('album').textContent).not.toMatch(/[↑↓]/)
    await clic(intestazione('titolo'))
    expect(sort('titolo')).toBe('descending')
    expect(intestazione('titolo').textContent).toContain('↓')
    await clic(intestazione('album'))
    expect(sort('titolo')).toBe('none')
    expect(sort('album')).toBe('ascending')
  })

  it('ordina anche per artista, album e durata', async () => {
    await mostra(<Banco />)
    await clic(intestazione('artista'))
    expect(ordine()).toEqual(['Zeta', 'Èco', 'albero'])
    await clic(intestazione('album'))
    expect(ordine()).toEqual(['Zeta', 'albero', 'Èco'])
    await clic(intestazione('durata'))
    expect(ordine()).toEqual(['Èco', 'albero', 'Zeta'])
    await clic(intestazione('durata'))
    expect(ordine()).toEqual(['Zeta', 'albero', 'Èco'])
  })

  it('il doppio clic suona dal brano della riga, nell’ordine mostrato', async () => {
    await mostra(<Banco />)
    await clic(intestazione('titolo'))
    await act(async () => {
      righe()[1].dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))
    })
    expect(azione).toHaveBeenCalledWith('suona-coda', { ids: ['c', 'a', 'b'], indice: 1 })
  })

  it('l’ordinamento si ricorda per vista: un elenco rinato lo ritrova, un’altra vista no', async () => {
    await mostra(<Banco vista="brani" />)
    await clic(intestazione('titolo'))
    await mostra(<div />)
    await mostra(<Banco vista="brani" />)
    expect(ordine()).toEqual(['albero', 'Èco', 'Zeta'])
    await mostra(<Banco vista="preferiti" />)
    expect(ordine()).toEqual(NATURALE)
    await mostra(<Banco vista="brani" />)
    expect(ordine()).toEqual(['albero', 'Èco', 'Zeta'])
  })

  it('tornare all’ordine naturale vale anche dopo un riavvio', async () => {
    await mostra(<Banco />)
    await clic(intestazione('titolo'))
    await clic(intestazione('titolo'))
    await clic(intestazione('titolo'))
    await mostra(<div />)
    await mostra(<Banco />)
    expect(ordine()).toEqual(NATURALE)
  })
})

describe('ordinamento in una playlist', () => {
  it('con un ordinamento attivo la maniglia sparisce, il trascinamento non riordina e un suggerimento lo spiega', async () => {
    await mostra(<Banco mostra="p1" vista="playlist:p1" />)
    expect(contenitore.querySelectorAll('.maniglia')).toHaveLength(3)
    expect(contenitore.querySelector('.nota-ordine')).toBeNull()
    await clic(intestazione('titolo'))
    expect(contenitore.querySelectorAll('.maniglia')).toHaveLength(0)
    expect(contenitore.querySelector('.nota-ordine')?.textContent).toContain('ordine della playlist')
    await trascina(righe()[0], 20, [[10, 30], [10, 110]])
    expect(salvate).toEqual([])
    expect(ordine()).toEqual(['albero', 'Èco', 'Zeta'])
  })

  it('il pulsante del suggerimento torna all’ordine della playlist, e il riordino ricomincia', async () => {
    await mostra(<Banco mostra="p1" vista="playlist:p1" />)
    await clic(intestazione('titolo'))
    await clic(contenitore.querySelector<HTMLElement>('.nota-ordine button')!)
    expect(ordine()).toEqual(NATURALE)
    expect(contenitore.querySelector('.nota-ordine')).toBeNull()
    await trascina(righe()[0], 20, [[10, 30], [10, 110]])
    expect(salvate.map((p) => p.brani)).toEqual([['b', 'c', 'a']])
  })

  it('«Togli da questa playlist» toglie la riga che si vede anche se è stata riordinata', async () => {
    await mostra(<Banco mostra="p1" vista="playlist:p1" />)
    await clic(intestazione('titolo'))
    const pulsante = righe()[1].querySelector<HTMLElement>('[aria-label^="Altre azioni per"]')!
    await clic(pulsante)
    const voce = (t: string) =>
      Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === t)
    expect(voce('Sposta su')).toBeUndefined()
    await clic(voce('Togli da questa playlist')!)
    expect(salvate.map((p) => p.brani)).toEqual([['b', 'c']])
  })
})

describe('una playlist fuori dalla modifica', () => {
  const voce = (t: string) =>
    Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === t)

  it('non ha la maniglia e il trascinamento non riordina', async () => {
    await mostra(<Banco mostra="p1" vista="playlist:p1" inModifica={false} />)
    expect(contenitore.querySelectorAll('.maniglia')).toHaveLength(0)
    expect(contenitore.querySelector('.elenco-brani.ordinabile')).toBeNull()
    await trascina(righe()[0], 20, [[10, 30], [10, 110]])
    expect(salvate).toEqual([])
    expect(ordine()).toEqual(NATURALE)
  })

  it('il menu del brano non offre «Sposta su» né «Sposta giù», ma «Togli da questa playlist» sì', async () => {
    await mostra(<Banco mostra="p1" vista="playlist:p1" inModifica={false} />)
    await clic(righe()[1].querySelector<HTMLElement>('[aria-label^="Altre azioni per"]')!)
    expect(voce('Sposta su')).toBeUndefined()
    expect(voce('Sposta giù')).toBeUndefined()
    expect(voce('Togli da questa playlist')).toBeDefined()
  })

  it('un brano si può ancora lasciare su un\'altra playlist della barra', async () => {
    await mostra(<Banco mostra="p1" vista="playlist:p1" inModifica={false} />)
    sotto = voceBarra('p2').querySelector('button')
    await trascina(righe()[0], 20, [[10, 30], [SULLA_BARRA, 30]])
    expect(salvate).toEqual([{ id: 'p2', nome: 'Seconda', brani: ['c', 'a'] }])
    expect(ordine()).toEqual(NATURALE)
  })

  it('in modifica il menu ha «Sposta giù» sulla prima riga', async () => {
    await mostra(<Banco mostra="p1" vista="playlist:p1" />)
    await clic(righe()[0].querySelector<HTMLElement>('[aria-label^="Altre azioni per"]')!)
    expect(voce('Sposta giù')).toBeDefined()
  })
})

describe('trascinare un brano su una playlist della barra', () => {
  it('sopra la voce si evidenzia, al rilascio il brano va in fondo alla playlist e compare l’avviso', async () => {
    await mostra(<Banco playlist={['a', 'c']} />)
    sotto = voceBarra('p1').querySelector('button')
    await trascina(righe()[1], 60, [[10, 62], [10, 70], [SULLA_BARRA, 70]], false)
    expect(voceBarra('p1').dataset.bersaglio).toBe('si')
    expect(voceBarra('p2').dataset.bersaglio).toBeUndefined()
    await act(async () => {
      window.dispatchEvent(puntatore('pointerup', 70, SULLA_BARRA))
    })
    expect(salvate).toEqual([{ id: 'p1', nome: 'Prima', brani: ['a', 'c', 'b'] }])
    expect(avviso).toHaveBeenCalledWith('Aggiunto a Prima')
    expect(voceBarra('p1').dataset.bersaglio).toBeUndefined()
    expect(ordine()).toEqual(NATURALE)
  })

  it('con un ordinamento attivo si trascina la riga che si vede', async () => {
    await mostra(<Banco playlist={['a', 'b']} />)
    await clic(intestazione('titolo'))
    sotto = voceBarra('p1').querySelector('li > button, button')
    await trascina(righe()[0], 20, [[10, 30], [SULLA_BARRA, 30]])
    expect(salvate).toEqual([{ id: 'p1', nome: 'Prima', brani: ['a', 'b', 'c'] }])
    expect(avviso).toHaveBeenCalledWith('Aggiunto a Prima')
  })

  it('un brano che la playlist ha già non si aggiunge: solo l’avviso, niente salvataggio', async () => {
    await mostra(<Banco />)
    sotto = voceBarra('p1').querySelector('button')
    await trascina(righe()[1], 60, [[10, 62], [10, 70], [SULLA_BARRA, 70]])
    expect(salvate).toEqual([])
    expect(avviso).toHaveBeenCalledExactlyOnceWith('Già in Prima')
    expect(ordine()).toEqual(NATURALE)
  })

  it('uscendo dalla voce prima del rilascio non succede niente, e la voce torna normale', async () => {
    await mostra(<Banco />)
    sotto = voceBarra('p1')
    await trascina(righe()[0], 20, [[10, 30], [SULLA_BARRA, 30]], false)
    expect(voceBarra('p1').dataset.bersaglio).toBe('si')
    sotto = null
    await act(async () => {
      window.dispatchEvent(puntatore('pointermove', 100, SULLA_BARRA))
    })
    expect(voceBarra('p1').dataset.bersaglio).toBeUndefined()
    await act(async () => {
      window.dispatchEvent(puntatore('pointerup', 100, SULLA_BARRA))
    })
    expect(salvate).toEqual([])
    expect(avviso).not.toHaveBeenCalled()
  })

  it('Esc annulla il trascinamento senza aggiungere niente', async () => {
    await mostra(<Banco />)
    sotto = voceBarra('p1')
    await trascina(righe()[0], 20, [[10, 30], [SULLA_BARRA, 30]], false)
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    })
    expect(voceBarra('p1').dataset.bersaglio).toBeUndefined()
    await act(async () => {
      window.dispatchEvent(puntatore('pointerup', 30, SULLA_BARRA))
    })
    expect(salvate).toEqual([])
  })

  it('un clic di pochi pixel sulla riga non aggiunge niente', async () => {
    await mostra(<Banco />)
    sotto = voceBarra('p1')
    await trascina(righe()[0], 20, [[10, 22]])
    expect(salvate).toEqual([])
  })

  it('se il salvataggio fallisce lo dice con un avviso', async () => {
    rifiuta = new Error('Disco pieno')
    await mostra(<Banco />)
    sotto = voceBarra('p2')
    await trascina(righe()[0], 20, [[10, 30], [SULLA_BARRA, 30]])
    expect(avviso).toHaveBeenCalledWith('Disco pieno')
    expect(avviso).not.toHaveBeenCalledWith('Aggiunto a Seconda')
  })

  describe('dentro una playlist', () => {
    it('trascinare su un’altra playlist la aggiunge e non riordina l’elenco', async () => {
      await mostra(<Banco mostra="p1" vista="playlist:p1" />)
      sotto = voceBarra('p2')
      await trascina(righe()[0], 20, [[10, 30], [10, 110], [SULLA_BARRA, 110]], false)
      expect(righe().some((r) => r.classList.contains('rilascio-sopra') || r.classList.contains('rilascio-sotto'))).toBe(false)
      await act(async () => {
        window.dispatchEvent(puntatore('pointerup', 110, SULLA_BARRA))
      })
      expect(salvate).toEqual([{ id: 'p2', nome: 'Seconda', brani: ['c', 'a'] }])
      expect(ordine()).toEqual(NATURALE)
    })

    it('la voce della playlist aperta non è un bersaglio: il rilascio riordina come prima', async () => {
      await mostra(<Banco mostra="p1" vista="playlist:p1" />)
      sotto = voceBarra('p1')
      await trascina(righe()[0], 20, [[10, 30], [10, 110], [SULLA_BARRA, 110]], false)
      expect(voceBarra('p1').dataset.bersaglio).toBeUndefined()
      await act(async () => {
        window.dispatchEvent(puntatore('pointerup', 110, SULLA_BARRA))
      })
      expect(salvate.map((p) => p.brani)).toEqual([['b', 'c', 'a']])
      expect(avviso).not.toHaveBeenCalled()
    })

    it('rilasciare nell’elenco, lontano dalla barra, riordina ancora', async () => {
      await mostra(<Banco mostra="p1" vista="playlist:p1" />)
      sotto = voceBarra('p2')
      await trascina(righe()[0], 20, [[10, 30], [SULLA_BARRA, 30], [10, 90], [10, 110]])
      expect(salvate.map((p) => p.brani)).toEqual([['b', 'c', 'a']])
      expect(voceBarra('p2').dataset.bersaglio).toBeUndefined()
    })
  })
})
