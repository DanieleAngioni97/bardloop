// @vitest-environment jsdom
import { act, useState } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Brano, Playlist } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { ElencoBrani } from './ElencoBrani'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const ALTEZZA_RIGA = 40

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

/** Una playlist che si comporta come il provider: salvare cambia la playlist che l'elenco riceve. */
function Banco({
  iniziale,
  mancanti = [],
  comandi = COMANDI,
  inPlaylist = true,
  inModifica = true,
}: {
  iniziale: Playlist
  mancanti?: string[]
  comandi?: Comandi
  inPlaylist?: boolean
  inModifica?: boolean
}) {
  const [p, setP] = useState(iniziale)
  const libreria = {
    playlist: [p],
    preferiti: [],
    alternaPreferito: async () => {},
    salvaPlaylist: async (nuova: Playlist) => {
      salvate.push(nuova)
      setP(nuova)
    },
  } as unknown as Libreria
  const brani = p.brani.filter((id) => !mancanti.includes(id)).map(brano)
  return (
    <ComandiContesto.Provider value={comandi}>
      <Contesto.Provider value={libreria}>
        <ElencoBrani brani={brani} conAlbum playlist={inPlaylist ? p : undefined} inModifica={inModifica} />
      </Contesto.Provider>
    </ComandiContesto.Provider>
  )
}

let contenitore: HTMLDivElement
let radice: Root

async function mostra(banco: React.ReactElement) {
  await act(async () => radice.render(banco))
}

const righe = () => Array.from(contenitore.querySelectorAll<HTMLElement>('.riga:not(.testa)'))
const ordine = () => righe().map((r) => r.querySelector('.titolo-nome')?.textContent)

function puntatore(tipo: string, y: number, extra: PointerEventInit = {}) {
  return new PointerEvent(tipo, {
    bubbles: true,
    clientX: 10,
    clientY: y,
    button: 0,
    isPrimary: true,
    pointerType: 'mouse',
    ...extra,
  })
}

/** Preme su una riga all'altezza `daY`, la porta ai punti `via` e rilascia sull'ultimo (senza rilasciare con `rilascia: false`). */
async function trascina(riga: HTMLElement, daY: number, via: number[], rilascia = true) {
  const maniglia = riga.querySelector('.maniglia') ?? riga
  await act(async () => {
    maniglia.dispatchEvent(puntatore('pointerdown', daY))
  })
  for (const y of via) {
    await act(async () => {
      window.dispatchEvent(puntatore('pointermove', y))
    })
  }
  if (rilascia) {
    await act(async () => {
      window.dispatchEvent(puntatore('pointerup', via[via.length - 1] ?? daY))
    })
  }
}

beforeEach(() => {
  salvate.length = 0
  avviso.mockClear()
  azione.mockClear()
  // jsdom non ha un layout: le righe stanno una sotto l'altra, alte ALTEZZA_RIGA, nell'ordine in cui sono nel DOM
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const i = this.classList.contains('riga') ? righe().indexOf(this) : -1
    const top = i * ALTEZZA_RIGA
    const bottom = top + ALTEZZA_RIGA
    return { x: 0, y: top, left: 0, right: 400, top, bottom, width: 400, height: ALTEZZA_RIGA, toJSON: () => ({}) }
  })
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
  document.body.classList.remove('trascina')
  vi.restoreAllMocks()
})

const PL = (...brani: string[]): Playlist => ({ id: 'p', nome: 'Mia', brani })

describe('trascinamento delle righe di una playlist', () => {
  it('ogni riga ha la maniglia, e fuori da una playlist non c’è', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    expect(contenitore.querySelectorAll('.riga:not(.testa) .maniglia')).toHaveLength(3)
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} inPlaylist={false} />)
    expect(contenitore.querySelectorAll('.maniglia')).toHaveLength(0)
  })

  it('una playlist con un solo brano non ha niente da riordinare', async () => {
    await mostra(<Banco iniziale={PL('a')} />)
    expect(contenitore.querySelectorAll('.maniglia')).toHaveLength(0)
  })

  it('lasciare una riga in fondo la sposta, salva l’ordine e l’elenco lo mostra', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    await trascina(righe()[0], 20, [30, 90, 110])
    expect(salvate).toEqual([PL('b', 'c', 'a')])
    expect(ordine()).toEqual(['B', 'C', 'A'])
  })

  it('lasciare una riga in cima la sposta in prima posizione', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    await trascina(righe()[2], 100, [60, 10, -5])
    expect(salvate).toEqual([PL('c', 'a', 'b')])
    expect(ordine()).toEqual(['C', 'A', 'B'])
  })

  it('durante il trascinamento la riga presa è attenuata e il posto di rilascio è segnato; Esc annulla senza salvare', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    await trascina(righe()[0], 20, [30, 70], false)
    expect(righe()[0].classList.contains('trascinata')).toBe(true)
    expect(righe()[2].classList.contains('rilascio-sopra')).toBe(true)
    expect(document.body.classList.contains('trascina')).toBe(true)
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    })
    expect(righe().some((r) => r.classList.contains('trascinata'))).toBe(false)
    expect(contenitore.querySelector('.rilascio-sopra, .rilascio-sotto')).toBeNull()
    expect(document.body.classList.contains('trascina')).toBe(false)
    await act(async () => {
      window.dispatchEvent(puntatore('pointerup', 70))
    })
    expect(salvate).toEqual([])
    expect(ordine()).toEqual(['A', 'B', 'C'])
  })

  it('in fondo all’elenco il posto è segnato sotto l’ultima riga', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    await trascina(righe()[0], 20, [30, 118], false)
    expect(righe()[2].classList.contains('rilascio-sotto')).toBe(true)
  })

  it('un movimento di pochi pixel è un clic, non un trascinamento', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    await trascina(righe()[0], 20, [22, 24])
    expect(salvate).toEqual([])
    expect(righe()[0].classList.contains('trascinata')).toBe(false)
  })

  it('rilasciare nel posto di partenza non salva niente', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    await trascina(righe()[1], 60, [50, 45])
    expect(salvate).toEqual([])
    await trascina(righe()[1], 60, [70, 75])
    expect(salvate).toEqual([])
  })

  it('con lo stesso brano più volte sposta la riga presa, non la prima uguale', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'a')} />)
    await trascina(righe()[2], 100, [60, 10, -5])
    expect(salvate).toEqual([PL('a', 'a', 'b')])
    expect(ordine()).toEqual(['A', 'A', 'B'])
    await trascina(righe()[0], 20, [60, 110])
    expect(salvate[1]).toEqual(PL('a', 'b', 'a'))
    expect(ordine()).toEqual(['A', 'B', 'A'])
  })

  it('i brani che la libreria non ha più restano nella playlist salvata', async () => {
    await mostra(<Banco iniziale={PL('a', 'x', 'b')} mancanti={['x']} />)
    expect(ordine()).toEqual(['A', 'B'])
    await trascina(righe()[0], 20, [60, 90])
    expect(salvate).toEqual([PL('x', 'b', 'a')])
  })

  it('mentre la playlist suona, il riordino non tocca la coda e il brano che suona resta evidenziato', async () => {
    const comandi = { ...COMANDI, branoCorrente: 'a', suona: true }
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} comandi={comandi} />)
    await trascina(righe()[0], 20, [60, 110])
    expect(ordine()).toEqual(['B', 'C', 'A'])
    expect(azione).not.toHaveBeenCalled()
    const corrente = righe().filter((r) => r.classList.contains('corrente'))
    expect(corrente).toHaveLength(1)
    expect(corrente[0].querySelector('.titolo-nome')?.textContent).toBe('A')
  })

  it('un clic su un pulsante della riga non avvia il trascinamento', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    const cuore = righe()[0].querySelector<HTMLElement>('.cuore')!
    await act(async () => {
      cuore.dispatchEvent(puntatore('pointerdown', 20))
    })
    await act(async () => {
      window.dispatchEvent(puntatore('pointermove', 110))
      window.dispatchEvent(puntatore('pointerup', 110))
    })
    expect(salvate).toEqual([])
  })
})

describe('Sposta su e Sposta giù nel menu del brano', () => {
  const apri = async (titolo: string) => {
    const pulsante = contenitore.querySelector<HTMLElement>(`[aria-label="Altre azioni per ${titolo}"]`)!
    await act(async () => pulsante.click())
  }
  const voce = (testo: string) =>
    Array.from(contenitore.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === testo)

  it('Sposta su porta il brano un posto più in alto, salva e riporta il fuoco sul brano spostato', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    await apri('B')
    await act(async () => voce('Sposta su')!.click())
    expect(salvate).toEqual([PL('b', 'a', 'c')])
    expect(ordine()).toEqual(['B', 'A', 'C'])
    expect(avviso).toHaveBeenCalledWith('«B» è ora al posto 1 di 3')
    expect(document.activeElement).toBe(righe()[0].querySelector('[aria-label="Altre azioni per B"]'))
  })

  it('Sposta giù porta il brano un posto più in basso', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    await apri('A')
    await act(async () => voce('Sposta giù')!.click())
    expect(salvate).toEqual([PL('b', 'a', 'c')])
    expect(ordine()).toEqual(['B', 'A', 'C'])
  })

  it('il primo brano non può salire e l’ultimo non può scendere: le voci sono spente e non fanno niente', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} />)
    await apri('A')
    expect(voce('Sposta su')!.getAttribute('aria-disabled')).toBe('true')
    expect(voce('Sposta giù')!.getAttribute('aria-disabled')).toBeNull()
    await act(async () => voce('Sposta su')!.click())
    expect(salvate).toEqual([])
    await act(async () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
    await apri('C')
    expect(voce('Sposta giù')!.getAttribute('aria-disabled')).toBe('true')
    expect(voce('Sposta su')!.getAttribute('aria-disabled')).toBeNull()
  })

  it('con brani duplicati sposta la riga su cui si è aperto il menu', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'a')} />)
    const secondo = righe()[2].querySelector<HTMLElement>('[aria-label="Altre azioni per A"]')!
    await act(async () => secondo.click())
    await act(async () => voce('Sposta su')!.click())
    expect(salvate).toEqual([PL('a', 'a', 'b')])
  })

  it('fuori da una playlist il menu non ha le voci di spostamento', async () => {
    await mostra(<Banco iniziale={PL('a', 'b', 'c')} inPlaylist={false} />)
    await apri('B')
    expect(voce('Sposta su')).toBeUndefined()
    expect(voce('Sposta giù')).toBeUndefined()
  })

  it('"Togli da questa playlist" toglie la riga giusta anche se la playlist ha brani non più in libreria', async () => {
    await mostra(<Banco iniziale={PL('a', 'x', 'b')} mancanti={['x']} />)
    await apri('B')
    await act(async () => voce('Togli da questa playlist')!.click())
    expect(salvate).toEqual([PL('a', 'x')])
  })
})
