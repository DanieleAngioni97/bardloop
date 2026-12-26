// @vitest-environment jsdom
import { act, createRef } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { registraEstensione, type ContestoVoceExtra, type Estensione } from '../lib/estensioni'
import { SheetEditor } from './SheetEditor'

const SCHEDA = {
  versione_formato: 2,
  file: 'a.mp3',
  titolo: 'Brano A',
  durata_s: 20,
  fine_s: 20,
  griglia: null,
  dissolvenze_ms: { salto: 10, loop: 30 },
  giro_battute: 4,
  sezioni: [
    { nome: 'INTRO', inizio_s: 0, pre_s: null, a_fine: 'loop' },
    { nome: 'VERSE', inizio_s: 5, pre_s: null, a_fine: 'loop' },
  ],
  note: '',
}

const STATO_FERMO = { brano: null, trasporto: 'fermo', sezioni: [], griglia: null, clic: { acceso: false, volume: 1, suono: 'legno' } }

const risposta = (corpo: unknown) =>
  Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(corpo) } as Response)

let radice: Root
let contenitore: HTMLElement
const toglie: Array<() => void> = []
const registra = (e: Estensione) => toglie.push(registraEstensione(e))

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      if (url.includes('/forma-onda')) return risposta({ punti_al_secondo: 10, picchi: [] })
      if (url.startsWith('/api/schede/a')) return risposta(SCHEDA)
      return risposta({})
    }),
  )
  Element.prototype.setPointerCapture = vi.fn()
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
  while (toglie.length) toglie.pop()!()
  delete (Element.prototype as { setPointerCapture?: unknown }).setPointerCapture
  vi.unstubAllGlobals()
})

const monta = async (stato: Record<string, unknown> = STATO_FERMO) => {
  await act(async () =>
    radice.render(
      <SheetEditor
        branoId="a"
        stato={stato as never}
        azione={() => {}}
        avviso={() => {}}
        onSporco={() => {}}
        onChiudi={() => {}}
        onScorciatoie={() => {}}
        attivo
        tasti={createRef()}
      />,
    ),
  )
  await act(async () => void (await new Promise((r) => setTimeout(r, 0))))
}

const evento = (tipo: string, extra: MouseEventInit = {}) => new MouseEvent(tipo, { bubbles: true, cancelable: true, ...extra })
const onda = () => contenitore.querySelector('.onda-piano')!
const segnaposto = (nome: string) => contenitore.querySelector<HTMLElement>(`.segnaposto[aria-label="Inizio di ${nome}"]`)!
const rigaSezione = (i: number) =>
  contenitore.querySelectorAll<HTMLElement>('table.sezioni-editor tbody tr:not(.avanzate):not(.fine)')[i]
const apriMenu = (bersaglio: Element, x = 60) =>
  act(async () => void bersaglio.dispatchEvent(evento('contextmenu', { clientX: x, clientY: 60 })))
const voci = () => [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].map((v) => v.textContent ?? '')
const voce = (testo: string) => [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((v) => v.textContent === testo)
const chiudiMenu = () => act(async () => void document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
const pulsantiTestata = () => [...contenitore.querySelectorAll('.vista-testa > button')].map((b) => b.getAttribute('aria-label') ?? b.textContent)
const pulsantePannello = () => contenitore.querySelector<HTMLButtonElement>('button[aria-label="Pannello prova"]')

const conVoce = (contesti: ContestoVoceExtra[] = [], esegui: () => void = () => {}): Estensione => ({
  id: 'prova',
  vociMenu: (c) => {
    contesti.push(c)
    return [{ id: 'voce', etichetta: 'Voce extra', esegui }]
  },
})

describe('SheetEditor: punti di estensione', () => {
  it('senza estensioni l\'editor non ha niente in più: né voci, né menu sulla riga, né pulsanti, né strati', async () => {
    await monta()
    const pulsanti = pulsantiTestata()
    await apriMenu(onda())
    expect(voci()).not.toContain('Voce extra')
    await chiudiMenu()
    await apriMenu(rigaSezione(1))
    expect(document.querySelector('[role="menu"]')).toBeNull()
    expect(pulsanti).not.toContain('Pannello prova')
    expect(onda().querySelector('[data-estensione-strato]')).toBeNull()
  })

  it('la voce extra compare nel menu dell\'onda con il punto cliccato, e si esegue', async () => {
    const esegui = vi.fn()
    const contesti: ContestoVoceExtra[] = []
    registra(conVoce(contesti, esegui))
    await monta()
    await apriMenu(onda(), 40)
    expect(voce('Voce extra')).toBeDefined()
    expect(contesti.at(-1)).toMatchObject({ branoId: 'a', tratto: null, sezione: null })
    expect(typeof contesti.at(-1)!.t).toBe('number')
    await act(async () => void voce('Voce extra')!.click())
    expect(esegui).toHaveBeenCalledTimes(1)
  })

  it('sul segnaposto di una sezione il contesto porta indice e nome', async () => {
    const contesti: ContestoVoceExtra[] = []
    registra(conVoce(contesti))
    await monta()
    await apriMenu(segnaposto('VERSE'))
    expect(voci()).toContain('Voce extra')
    expect(contesti.at(-1)!.sezione).toEqual({ indice: 1, nome: 'VERSE' })
  })

  it('tasto destro sulla riga di una sezione: un menu con le sole voci extra, con quella sezione', async () => {
    const contesti: ContestoVoceExtra[] = []
    registra(conVoce(contesti))
    await monta()
    await apriMenu(rigaSezione(1))
    expect(voci()).toEqual(['Voce extra'])
    expect(contesti.at(-1)).toMatchObject({ branoId: 'a', t: 5, tratto: null, sezione: { indice: 1, nome: 'VERSE' } })
  })

  it('le voci extra stanno in un gruppo a parte: una linea prima, mai in coda; sulla riga nessuna linea', async () => {
    registra(conVoce())
    await monta()
    await apriMenu(onda())
    const figli = [...document.querySelectorAll('[role="menu"] > *')]
    const extra = figli.findIndex((f) => f.textContent === 'Voce extra')
    expect(extra).toBeGreaterThan(0)
    expect(figli[extra - 1].tagName).toBe('HR')
    expect(figli.at(-1)!.textContent).toBe('Voce extra')
    await chiudiMenu()
    await apriMenu(rigaSezione(1))
    expect(document.querySelector('[role="menu"] hr')).toBeNull()
  })

  it('senza voci extra il menu dell\'onda non finisce con una linea', async () => {
    await monta()
    await apriMenu(onda())
    const figli = [...document.querySelectorAll('[role="menu"] > *')]
    expect(figli.length).toBeGreaterThan(1)
    expect(figli.at(-1)!.tagName).not.toBe('HR')
  })

  it('un\'estensione senza voci per quel contesto: la riga non apre niente', async () => {
    registra({ id: 'prova', vociMenu: () => [] })
    await monta()
    await apriMenu(rigaSezione(1))
    expect(document.querySelector('[role="menu"]')).toBeNull()
  })

  it('il pannello ha il suo pulsante nella testata e si apre e si chiude', async () => {
    registra({
      id: 'prova',
      pannello: {
        id: 'p',
        etichetta: 'Pannello prova',
        icona: <span>i</span>,
        Componente: ({ branoId, sporco }) => (
          <p>
            pannello di {branoId}: {sporco ? 'con modifiche non salvate' : 'tutto salvato'}
          </p>
        ),
      },
    })
    await monta()
    expect(pulsantePannello()).not.toBeNull()
    expect(contenitore.textContent).not.toContain('pannello di a')
    await act(async () => void pulsantePannello()!.click())
    expect(contenitore.textContent).toContain('pannello di a: tutto salvato')
    expect(pulsantePannello()!.getAttribute('aria-pressed')).toBe('true')
    await act(async () => void pulsantePannello()!.click())
    expect(contenitore.textContent).not.toContain('pannello di a')
  })

  it('il pannello sa se la bozza ha modifiche non salvate', async () => {
    registra({
      id: 'prova',
      pannello: {
        id: 'p',
        etichetta: 'Pannello prova',
        icona: null,
        Componente: ({ sporco }) => <p>{sporco ? 'con modifiche non salvate' : 'tutto salvato'}</p>,
      },
    })
    await monta()
    await act(async () => void pulsantePannello()!.click())
    expect(contenitore.textContent).toContain('tutto salvato')
    const nomiStandard = [...contenitore.querySelectorAll('button')].find((b) => b.textContent === 'Nomi standard')!
    await act(async () => void nomiStandard.click())
    expect(contenitore.textContent).toContain('con modifiche non salvate')
  })

  it('un pannello non disponibile non ha il pulsante', async () => {
    registra({ id: 'prova', disponibile: () => false, pannello: { id: 'p', etichetta: 'Pannello prova', icona: null, Componente: () => <p /> } })
    await monta()
    expect(pulsantePannello()).toBeNull()
  })

  it('una voce extra può aprire il pannello', async () => {
    registra({
      id: 'prova',
      vociMenu: (c) => [{ id: 'voce', etichetta: 'Voce extra', esegui: () => c.apriPannello('p') }],
      pannello: { id: 'p', etichetta: 'Pannello prova', icona: null, Componente: () => <p>dentro il pannello</p> },
    })
    await monta()
    await apriMenu(onda())
    await act(async () => void voce('Voce extra')!.click())
    expect(contenitore.textContent).toContain('dentro il pannello')
  })

  it('lo strato sta dentro l\'onda e riceve brano, scheda e scala', async () => {
    registra({
      id: 'prova',
      strato: ({ branoId, scheda, pixelAlSecondo }) => (
        <div data-estensione-strato>
          {branoId}/{scheda.sezioni.length}/{pixelAlSecondo > 0 ? 'scala' : 'senza scala'}
        </div>
      ),
    })
    await monta()
    expect(onda().querySelector('[data-estensione-strato]')?.textContent).toBe('a/2/scala')
  })

  describe.each([
    ['brano fermo', STATO_FERMO],
    ['brano in riproduzione', { ...STATO_FERMO, brano: { id: 'a' }, trasporto: 'suona' }],
    ['brano in pausa', { ...STATO_FERMO, brano: { id: 'a' }, trasporto: 'pausa' }],
    ['brano in caricamento', { ...STATO_FERMO, brano: { id: 'a' }, trasporto: 'caricamento' }],
    ['nel lettore un brano diverso', { ...STATO_FERMO, brano: { id: 'b' }, trasporto: 'suona' }],
  ])('con %s', (_nome, stato) => {
    it('i due menu hanno la voce extra e il pannello si apre', async () => {
      registra({
        ...conVoce(),
        pannello: { id: 'p', etichetta: 'Pannello prova', icona: null, Componente: () => <p>dentro il pannello</p> },
      })
      await monta(stato)
      await apriMenu(onda())
      expect(voci()).toContain('Voce extra')
      await chiudiMenu()
      await apriMenu(rigaSezione(0))
      expect(voci()).toEqual(['Voce extra'])
      await chiudiMenu()
      await act(async () => void pulsantePannello()!.click())
      expect(contenitore.textContent).toContain('dentro il pannello')
    })
  })
})
