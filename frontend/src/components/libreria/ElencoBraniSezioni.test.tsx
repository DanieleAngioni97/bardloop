// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Brano } from '../../api'
import { ComandiContesto, type Comandi } from '../../comandi'
import { Contesto, type Libreria } from '../../libreria-contesto'
import { sezioniElenchi } from '../../useSezioniElenchi'
import { ElencoBrani } from './ElencoBrani'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

// le preferenze vere parlano col server: qui stanno in memoria
const memoria = vi.hoisted(() => new Map<string, string>())
vi.mock('../../lib/preferenze', () => ({
  preferenze: {
    leggi: (k: string) => memoria.get(k) ?? null,
    scrivi: (k: string, v: string) => void memoria.set(k, v),
  },
}))

const brano = (id: string, sezioni: string[]): Brano => ({
  id,
  percorso: `${id}.mp3`,
  titolo: id.toUpperCase(),
  artista: 'Artista',
  album: 'Album',
  durata_s: 200,
  ha_scheda: sezioni.length > 0,
  sezioni,
  preferito: false,
  album_id: 'album',
})

const COMANDI: Comandi = {
  azione: () => {},
  vai: () => {},
  apriScheda: () => {},
  avviso: () => {},
  branoCorrente: null,
  suona: false,
  ascolto: { brano: null, sezione: null, inAttesa: null, passaggio: null },
}
const LIBRERIA = { playlist: [], preferiti: [], alternaPreferito: async () => {} } as unknown as Libreria

let contenitore: HTMLDivElement
let radice: Root

async function mostra(brani: Brano[], comandi: Comandi = COMANDI, scorrevole = false) {
  const elenco = (
    <ComandiContesto.Provider value={comandi}>
      <Contesto.Provider value={LIBRERIA}>
        <ElencoBrani brani={brani} conAlbum />
      </Contesto.Provider>
    </ComandiContesto.Provider>
  )
  await act(async () => radice.render(scorrevole ? <div id="scorre" style={{ overflowY: 'auto' }}>{elenco}</div> : elenco))
}

const pulsante = () => contenitore.querySelector<HTMLButtonElement>('.testa-titolo button.mostra-sezioni')!
const riquadri = () => contenitore.querySelectorAll('.anteprima-sezioni')
const miniature = () => Array.from(contenitore.querySelectorAll<HTMLElement>('.sezioni-mini'))

const CINQUE = ['INTRO', 'A', 'B', 'C', 'CODA']

beforeEach(() => {
  memoria.clear()
  contenitore = document.createElement('div')
  document.body.append(contenitore)
  radice = createRoot(contenitore)
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
})

describe('pulsante «Sezioni» nell\'intestazione', () => {
  it('sta nella colonna Titolo, dopo Titolo e Artista, ed è acceso di fabbrica', async () => {
    await mostra([brano('a', CINQUE)])
    const testa = contenitore.querySelector('.testa-titolo')!
    const figli = Array.from(testa.children)
    expect(figli).toHaveLength(3)
    expect(figli[2]).toBe(pulsante())
    expect(pulsante().className).toBe('icona con-icona mostra-sezioni')
    expect(pulsante().getAttribute('aria-label')).toBe('Sezioni dei brani')
    expect(pulsante().getAttribute('aria-pressed')).toBe('true')
    expect(pulsante().textContent).toBe('Sezioni')
    expect(pulsante().querySelector('svg')).not.toBeNull()
  })

  it('il tooltip dice cosa farà il clic e con quale tasto, Cmd sul Mac e Ctrl altrove', async () => {
    await mostra([brano('a', CINQUE)])
    expect(pulsante().title).toMatch(/^Nascondi le sezioni \((Cmd|Ctrl)\+Maiusc\+E\)$/)
    await act(async () => pulsante().click())
    expect(pulsante().title).toMatch(/^Mostra le sezioni \((Cmd|Ctrl)\+Maiusc\+E\)$/)
  })

  it('il clic nasconde i riquadri, lascia la mappa in miniatura e salva la scelta', async () => {
    await mostra([brano('a', CINQUE), brano('b', [])])
    expect(riquadri()).toHaveLength(1)
    expect(miniature()).toHaveLength(0)
    await act(async () => pulsante().click())
    expect(pulsante().getAttribute('aria-pressed')).toBe('false')
    expect(riquadri()).toHaveLength(0)
    expect(miniature()).toHaveLength(1)
    expect(memoria.get('sezioni-elenchi')).toBe('no')
    await act(async () => pulsante().click())
    expect(riquadri()).toHaveLength(1)
    expect(miniature()).toHaveLength(0)
    expect(memoria.get('sezioni-elenchi')).toBe('si')
  })

  it('l\'icona cambia con lo stato, non solo il colore', async () => {
    await mostra([brano('a', CINQUE)])
    const acceso = pulsante().querySelector('svg')!.innerHTML
    await act(async () => pulsante().click())
    expect(pulsante().querySelector('svg')!.innerHTML).not.toBe(acceso)
  })

  it('la scelta salvata vale all\'avvio: nascoste restano nascoste', async () => {
    memoria.set('sezioni-elenchi', 'no')
    await mostra([brano('a', CINQUE)])
    expect(riquadri()).toHaveLength(0)
    expect(miniature()).toHaveLength(1)
    expect(pulsante().getAttribute('aria-pressed')).toBe('false')
  })

  it('la scorciatoia cambia l\'elenco già aperto, senza toccare il pulsante', async () => {
    await mostra([brano('a', CINQUE)])
    await act(async () => sezioniElenchi.alterna())
    expect(riquadri()).toHaveLength(0)
    expect(miniature()).toHaveLength(1)
    expect(pulsante().getAttribute('aria-pressed')).toBe('false')
    await act(async () => sezioniElenchi.alterna())
    expect(riquadri()).toHaveLength(1)
  })
})

describe('mappa in miniatura con le sezioni nascoste', () => {
  beforeEach(() => memoria.set('sezioni-elenchi', 'no'))

  it('sta dopo il titolo, ha una tacca per sezione ed è un\'immagine con il suo nome', async () => {
    await mostra([brano('a', CINQUE)])
    const mini = miniature()[0]
    expect(mini.parentElement?.className).toBe('titolo')
    expect(mini.previousElementSibling?.className).toBe('titolo-nome')
    expect(mini.getAttribute('role')).toBe('img')
    expect(mini.getAttribute('aria-label')).toBe('Adaptive, 5 sezioni')
    expect(mini.title).toBe('Adaptive, 5 sezioni')
    expect(mini.querySelectorAll('i')).toHaveLength(5)
  })

  it('un brano senza scheda non ha la mappa, e la riga non riserva spazio per i riquadri', async () => {
    await mostra([brano('a', CINQUE), brano('b', [])])
    expect(miniature()).toHaveLength(1)
    const righe = contenitore.querySelectorAll('.riga:not(.testa)')
    expect(righe[0].className).not.toContain('con-sezioni')
    expect(righe[1].className).not.toContain('con-sezioni')
  })

  it('la sezione che suona è alta e ciano, quella in attesa alta e ambra, le altre basse', async () => {
    const ascolto = { brano: 'a', sezione: 1, inAttesa: 3, passaggio: null }
    await mostra([brano('a', CINQUE)], { ...COMANDI, ascolto })
    const tacche = Array.from(miniature()[0].querySelectorAll('i')).map((i) => i.className)
    expect(tacche).toEqual(['', 'corrente', '', 'in-attesa', ''])
  })
})

describe('scorrimento dopo il cambio', () => {
  const ALTA = 90
  const BASSA = 50
  const TESTA = 30
  let scorrimento = 0

  beforeEach(() => {
    scorrimento = 0
    // jsdom non fa il layout: le righe hanno l'altezza che avrebbero (alta con i riquadri, bassa senza)
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      if (this.id === 'scorre') return { top: 0, bottom: 400, height: 400 } as DOMRect
      const righe = Array.from(this.closest('.elenco-brani')?.querySelectorAll('.riga:not(.testa)') ?? [])
      const indice = righe.indexOf(this)
      if (indice < 0) return { top: 0, bottom: 0, height: 0 } as DOMRect
      const alta = (r: Element) => r.className.includes('con-sezioni')
      const prima = righe.slice(0, indice).reduce((somma, r) => somma + (alta(r) ? ALTA : BASSA), 0)
      const top = TESTA + prima - scorrimento
      return { top, bottom: top + (alta(this) ? ALTA : BASSA), height: alta(this) ? ALTA : BASSA } as DOMRect
    })
  })

  afterEach(() => vi.restoreAllMocks())

  async function conScorrimento(inizio: number) {
    await mostra(['a', 'b', 'c', 'd', 'e', 'f'].map((id) => brano(id, CINQUE)), COMANDI, true)
    const scorre = contenitore.querySelector<HTMLElement>('#scorre')!
    Object.defineProperty(scorre, 'scrollTop', { get: () => scorrimento, set: (v: number) => void (scorrimento = v) })
    scorrimento = inizio
    return scorre
  }

  const topDellaRiga = (indice: number) =>
    contenitore.querySelectorAll<HTMLElement>('.riga:not(.testa)')[indice].getBoundingClientRect().top

  it('nascondendo le sezioni la prima riga visibile resta dov\'è', async () => {
    await conScorrimento(130)
    // la riga 1 è la prima visibile: sta a 30 + 90 - 130 = -10
    expect(topDellaRiga(1)).toBe(-10)
    await act(async () => pulsante().click())
    expect(topDellaRiga(1)).toBe(-10)
    expect(scorrimento).toBe(90)
  })

  it('mostrandole di nuovo, idem; anche con la scorciatoia', async () => {
    memoria.set('sezioni-elenchi', 'no')
    await mostra(['a', 'b', 'c', 'd', 'e', 'f'].map((id) => brano(id, CINQUE)), COMANDI, true)
    const scorre = contenitore.querySelector<HTMLElement>('#scorre')!
    Object.defineProperty(scorre, 'scrollTop', { get: () => scorrimento, set: (v: number) => void (scorrimento = v) })
    scorrimento = 90
    // alte 50: la riga 1 è a 30 + 50 - 90 = -10
    expect(topDellaRiga(1)).toBe(-10)
    await act(async () => sezioniElenchi.alterna())
    expect(topDellaRiga(1)).toBe(-10)
    expect(scorrimento).toBe(130)
  })

  it('in cima alla pagina non si sposta niente', async () => {
    await conScorrimento(0)
    await act(async () => pulsante().click())
    expect(scorrimento).toBe(0)
  })
})
