// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Passaggio, Playlist, StatoLettore, VoceCoda } from '../api'
import { ComandiContesto, type Comandi } from '../comandi'
import { Contesto, type Libreria } from '../libreria-contesto'
import { QueueView } from './QueueView'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const ALTEZZA_RIGA = 40
const voce = (id: string): VoceCoda => ({ id, titolo: id.toUpperCase(), artista: `Artista ${id}`, durata_s: 125 })

const azione = vi.fn()
const avviso = vi.fn()
const salvaPlaylist = vi.fn<(p: Playlist) => Promise<void>>().mockResolvedValue(undefined)
const PLAYLIST: Playlist = { id: 'mia', nome: 'Mia', brani: ['x'] }
const LIBRERIA = { playlist: [PLAYLIST], salvaPlaylist } as unknown as Libreria
const COMANDI: Comandi = {
  azione,
  vai: () => {},
  apriScheda: () => {},
  avviso,
  branoCorrente: null,
  suona: true,
  ascolto: { brano: null, sezione: null, inAttesa: null, passaggio: null },
}

const stato = (ids: string[], indice: number, extra: Partial<StatoLettore> = {}) =>
  ({ coda: ids.map(voce), indice_coda: indice, trasporto: 'suona', passaggio: null, casuale: false, ...extra }) as StatoLettore

let contenitore: HTMLDivElement
let radice: Root

async function mostra(s: StatoLettore) {
  await act(async () =>
    radice.render(
      <ComandiContesto.Provider value={COMANDI}>
        <Contesto.Provider value={LIBRERIA}>
          <QueueView stato={s} />
        </Contesto.Provider>
      </ComandiContesto.Provider>,
    ),
  )
}

const testi = (selettore: string) =>
  Array.from(contenitore.querySelectorAll(selettore), (e) => e.querySelector('.titolo-nome')?.textContent)
const prossimi = () => Array.from(contenitore.querySelectorAll<HTMLElement>('.coda-prossimi .riga:not(.testa)'))
const gruppo = (nome: string) =>
  Array.from(contenitore.querySelectorAll('h2')).find((h) => h.textContent === nome)

function puntatore(tipo: string, y: number, x = 10) {
  return new PointerEvent(tipo, { bubbles: true, clientX: x, clientY: y, button: 0, isPrimary: true, pointerType: 'mouse' })
}

/** Cosa c'è sotto il puntatore a sinistra della finestra (x = SULLA_BARRA): la barra laterale, nei test una voce finta. */
let sotto: Element | null = null
const SULLA_BARRA = 5

async function trascina(riga: HTMLElement, daY: number, via: number[], x = 10) {
  await act(async () => {
    ;(riga.querySelector('.maniglia') ?? riga).dispatchEvent(puntatore('pointerdown', daY))
  })
  for (const y of via) {
    await act(async () => {
      window.dispatchEvent(puntatore('pointermove', y, x))
    })
  }
  await act(async () => {
    window.dispatchEvent(puntatore('pointerup', via[via.length - 1] ?? daY, x))
  })
}

async function apriMenu(riga: HTMLElement) {
  await act(async () => {
    riga.querySelector<HTMLElement>('.menu-azioni > .icona')?.click()
  })
}

const voceMenu = (riga: HTMLElement, nome: string) =>
  Array.from(riga.querySelectorAll<HTMLElement>('[role="menuitem"]')).find((v) => v.textContent === nome)

beforeEach(() => {
  azione.mockClear()
  avviso.mockClear()
  salvaPlaylist.mockClear()
  sotto = null
  document.elementFromPoint = (x: number) => (x === SULLA_BARRA ? sotto : null)
  // jsdom non ha un layout: le righe dei prossimi stanno una sotto l'altra
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const i = this.classList.contains('riga') ? prossimi().indexOf(this) : -1
    const top = i * ALTEZZA_RIGA
    return { x: 0, y: top, left: 0, right: 400, top, bottom: top + ALTEZZA_RIGA, width: 400, height: ALTEZZA_RIGA, toJSON: () => ({}) }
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
  delete (document as { elementFromPoint?: unknown }).elementFromPoint
})

describe('QueueView: i gruppi', () => {
  it('distingue quello che suona dai prossimi e da quelli già suonati', async () => {
    await mostra(stato(['a', 'b', 'c', 'd'], 1))

    expect(gruppo('In riproduzione')).toBeTruthy()
    expect(testi('.coda-corrente .riga')).toEqual(['B'])
    expect(gruppo('Prossimi')).toBeTruthy()
    expect(testi('.coda-prossimi .riga')).toEqual(['C', 'D'])
    expect(gruppo('Già suonati')).toBeTruthy()
    expect(testi('.coda-suonati .riga')).toEqual(['A'])
  })

  it('senza brani già suonati non mostra quel gruppo', async () => {
    await mostra(stato(['a', 'b'], 0))

    expect(gruppo('Già suonati')).toBeUndefined()
    expect(testi('.coda-prossimi .riga')).toEqual(['B'])
  })

  it("con un solo brano dice che dopo non c'è niente e come aggiungere", async () => {
    await mostra(stato(['a'], 0))

    expect(prossimi()).toHaveLength(0)
    expect(contenitore.textContent).toContain('Dopo questo brano non c’è niente')
  })

  it('con la coda vuota invita a sceglierne uno', async () => {
    await mostra(stato([], -1))

    expect(gruppo('In riproduzione')).toBeUndefined()
    expect(contenitore.textContent).toContain('La coda è vuota')
  })

  it('senza un brano in corso tutta la coda è nei prossimi', async () => {
    await mostra(stato(['a', 'b'], -1, { trasporto: 'fermo' }))

    expect(gruppo('In riproduzione')).toBeUndefined()
    expect(testi('.coda-prossimi .riga')).toEqual(['A', 'B'])
  })

  it('il brano che suona mostra le barrette, in pausa no', async () => {
    await mostra(stato(['a', 'b'], 0))
    expect(contenitore.querySelector('.coda-corrente .equalizzatore')).toBeTruthy()

    await mostra(stato(['a', 'b'], 0, { trasporto: 'pausa' }))
    expect(contenitore.querySelector('.coda-corrente .equalizzatore')).toBeNull()
  })
})

describe('QueueView: suonare una voce', () => {
  it('il clic sul titolo di un prossimo lo suona dov’è, senza rimescolare la coda', async () => {
    await mostra(stato(['a', 'b', 'c', 'd'], 1))

    await act(async () => {
      prossimi()[1].querySelector<HTMLElement>('.titolo-nome')?.click()
    })

    expect(azione).toHaveBeenCalledExactlyOnceWith('suona-dalla-coda', { indice: 3 })
  })

  it('il pulsante ▶ di un brano già suonato lo suona', async () => {
    await mostra(stato(['a', 'b', 'c'], 2))

    await act(async () => {
      contenitore.querySelector<HTMLElement>('.coda-suonati .suona-riga')?.click()
    })

    expect(azione).toHaveBeenCalledExactlyOnceWith('suona-dalla-coda', { indice: 0 })
  })
})

describe('QueueView: riordino col trascinamento', () => {
  it('trascinare un prossimo sotto il vicino chiede lo spostamento con i posti della coda intera', async () => {
    await mostra(stato(['a', 'b', 'c', 'd', 'e'], 1))

    await trascina(prossimi()[0], 20, [30, 70])

    expect(azione).toHaveBeenCalledExactlyOnceWith('sposta-in-coda', { da: 2, a: 3 })
  })

  it("trascinare l'ultimo in cima ai prossimi lo porta subito dopo quello che suona", async () => {
    await mostra(stato(['a', 'b', 'c', 'd', 'e'], 1))

    await trascina(prossimi()[2], 100, [60, 5])

    expect(azione).toHaveBeenCalledExactlyOnceWith('sposta-in-coda', { da: 4, a: 2 })
  })

  it('rilasciare dov’era non chiede niente', async () => {
    await mostra(stato(['a', 'b', 'c', 'd'], 0))

    await trascina(prossimi()[1], 60, [66, 62])

    expect(azione).not.toHaveBeenCalled()
  })

  it('il brano che suona non ha la maniglia e non si trascina', async () => {
    await mostra(stato(['a', 'b', 'c'], 0))
    const corrente = contenitore.querySelector<HTMLElement>('.coda-corrente .riga')

    expect(corrente?.querySelector('.maniglia')).toBeNull()
    await trascina(corrente as HTMLElement, 20, [60, 90])

    expect(azione).not.toHaveBeenCalled()
  })

  it('i prossimi hanno la maniglia', async () => {
    await mostra(stato(['a', 'b', 'c'], 0))

    expect(prossimi().every((r) => r.querySelector('.maniglia'))).toBe(true)
  })

  it('il brano che sta arrivando resta dov’è: né si prende, né si passa davanti', async () => {
    const passaggio: Passaggio = { brano: 'c', sezione: null, caricato: false, titolo: 'c', nome_sezione: null, al_secondo: null }
    await mostra(stato(['a', 'b', 'c', 'd', 'e'], 1, { passaggio }))

    await trascina(prossimi()[0], 20, [60, 100])
    await trascina(prossimi()[2], 100, [50, 5])

    expect(azione).not.toHaveBeenCalled()
    await trascina(prossimi()[1], 60, [100, 110])
    expect(azione).toHaveBeenCalledExactlyOnceWith('sposta-in-coda', { da: 3, a: 4 })
  })

  it('lasciare un prossimo su una playlist della barra lo aggiunge in fondo, senza spostarlo nella coda', async () => {
    const voce = document.createElement('div')
    voce.dataset.playlistId = 'mia'
    contenitore.appendChild(voce)
    sotto = voce
    await mostra(stato(['a', 'b', 'c', 'd'], 0))

    await trascina(prossimi()[1], 60, [70, 75], SULLA_BARRA)

    expect(salvaPlaylist).toHaveBeenCalledExactlyOnceWith({ ...PLAYLIST, brani: ['x', 'c'] })
    expect(avviso).toHaveBeenCalledWith('Aggiunto a Mia')
    expect(azione).not.toHaveBeenCalled()
  })

  it('un prossimo che la playlist ha già non si aggiunge: solo l’avviso, niente salvataggio', async () => {
    const voce = document.createElement('div')
    voce.dataset.playlistId = 'mia'
    contenitore.appendChild(voce)
    sotto = voce
    await mostra(stato(['a', 'b', 'x', 'd'], 0))

    await trascina(prossimi()[1], 60, [70, 75], SULLA_BARRA)

    expect(salvaPlaylist).not.toHaveBeenCalled()
    expect(avviso).toHaveBeenCalledExactlyOnceWith('Già in Mia')
  })

  it('Esc a metà trascinamento annulla', async () => {
    await mostra(stato(['a', 'b', 'c', 'd'], 0))
    await act(async () => {
      prossimi()[0].querySelector('.maniglia')?.dispatchEvent(puntatore('pointerdown', 20))
    })
    await act(async () => {
      window.dispatchEvent(puntatore('pointermove', 90))
    })

    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    })
    await act(async () => {
      window.dispatchEvent(puntatore('pointerup', 90))
    })

    expect(azione).not.toHaveBeenCalled()
  })
})

describe('QueueView: il menu di una voce', () => {
  it('«Togli dalla coda» chiede di togliere quella voce, col suo posto nella coda', async () => {
    await mostra(stato(['a', 'b', 'c', 'd'], 1))
    const riga = prossimi()[1]

    await apriMenu(riga)
    await act(async () => voceMenu(riga, 'Togli dalla coda')?.click())

    expect(azione).toHaveBeenCalledExactlyOnceWith('togli-dalla-coda', { indice: 3 })
  })

  it('anche un brano già suonato si toglie', async () => {
    await mostra(stato(['a', 'b', 'c'], 2))
    const riga = contenitore.querySelector<HTMLElement>('.coda-suonati .riga') as HTMLElement

    await apriMenu(riga)
    await act(async () => voceMenu(riga, 'Togli dalla coda')?.click())

    expect(azione).toHaveBeenCalledExactlyOnceWith('togli-dalla-coda', { indice: 0 })
  })

  it('«Sposta giù» è l’alternativa da tastiera al trascinamento', async () => {
    await mostra(stato(['a', 'b', 'c', 'd'], 0))
    const riga = prossimi()[0]

    await apriMenu(riga)
    await act(async () => voceMenu(riga, 'Sposta giù')?.click())

    expect(azione).toHaveBeenCalledExactlyOnceWith('sposta-in-coda', { da: 1, a: 2 })
  })

  it('«Sposta su» sul primo dei prossimi e «Sposta giù» sull’ultimo sono spente', async () => {
    await mostra(stato(['a', 'b', 'c'], 0))
    const prima = prossimi()[0]
    const ultima = prossimi()[1]

    await apriMenu(prima)
    expect(voceMenu(prima, 'Sposta su')?.getAttribute('aria-disabled')).toBe('true')
    await act(async () => voceMenu(prima, 'Sposta su')?.click())
    await apriMenu(ultima)
    expect(voceMenu(ultima, 'Sposta giù')?.getAttribute('aria-disabled')).toBe('true')
    await act(async () => voceMenu(ultima, 'Sposta giù')?.click())

    expect(azione).not.toHaveBeenCalled()
  })

  it('un brano già suonato non ha le voci di spostamento', async () => {
    await mostra(stato(['a', 'b'], 1))
    const riga = contenitore.querySelector<HTMLElement>('.coda-suonati .riga') as HTMLElement

    await apriMenu(riga)

    expect(voceMenu(riga, 'Sposta su')).toBeUndefined()
    expect(voceMenu(riga, 'Togli dalla coda')).toBeTruthy()
  })
})
