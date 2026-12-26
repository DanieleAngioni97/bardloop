// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { StatoLettore } from './api'

const conteggio = vi.hoisted(() => ({ elenco: 0 }))

// l'elenco vero, con un contatore dei suoi disegni
vi.mock('./components/libreria/ElencoBrani', async (importaOriginale) => {
  const originale = await importaOriginale<typeof import('./components/libreria/ElencoBrani')>()
  return {
    ...originale,
    ElencoBrani: (props: Parameters<typeof originale.ElencoBrani>[0]) => {
      conteggio.elenco += 1
      return originale.ElencoBrani(props)
    },
  }
})

const { default: App } = await import('./App')

const BRANO = {
  id: 'a',
  percorso: 'a.mp3',
  titolo: 'Brano A',
  artista: 'Artista',
  album: 'Album',
  durata_s: 200,
  ha_scheda: true,
  sezioni: ['INTRO', 'VERSE'],
  preferito: false,
  album_id: 'album',
}

const stato = (extra: Partial<StatoLettore> = {}): StatoLettore =>
  ({
    trasporto: 'suona',
    modalita: 'adaptive',
    adaptive_attivo: true,
    brano: BRANO,
    posizione_s: 1,
    battuta: 1,
    griglia: null,
    sezioni: [
      { indice: 0, nome: 'INTRO', pre_s: 0, inizio_s: 0, fine_s: 10, a_fine: 'loop', vuota: false },
      { indice: 1, nome: 'VERSE', pre_s: 10, inizio_s: 10, fine_s: 20, a_fine: 'loop', vuota: false },
    ],
    sezione: 0,
    in_attesa: null,
    passaggio: null,
    coda: [{ id: 'a', titolo: 'Brano A', artista: 'Artista', durata_s: 200 }],
    indice_coda: 0,
    volume: 0.8,
    muto: false,
    clic: { acceso: false, volume: 0.5, suono: 'legno' },
    dissolvenza: 'brano',
    motore: { stato: 'attivo', messaggio: null },
    libreria_pronta: true,
    errore: null,
    soundboard: {
      attiva: null,
      accesi: [],
      colpi: [],
      scena: null,
      volume: 1,
      volumi: {},
      musica_abbassata: false,
      sfuma_fino_ms: 0,
      file: {},
    },
    ...extra,
  }) as unknown as StatoLettore

class FinteSocket {
  static tutte: FinteSocket[] = []
  onopen: (() => void) | null = null
  onmessage: ((e: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  constructor() {
    FinteSocket.tutte.push(this)
  }
  close() {}
}

const risposta = (corpo: unknown) =>
  Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(corpo) } as Response)

let radice: Root
let contenitore: HTMLElement

const attendi = () => act(async () => void (await new Promise((r) => setTimeout(r, 0))))
const invia = (messaggio: StatoLettore) =>
  act(() => {
    FinteSocket.tutte[0].onmessage?.({ data: JSON.stringify(messaggio) })
  })
const testo = (selettore: string) => contenitore.querySelector(selettore)?.textContent
const dellaBarra = (selettore: string) => contenitore.querySelector(`.player-bar ${selettore}`)

beforeEach(async () => {
  conteggio.elenco = 0
  FinteSocket.tutte = []
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  vi.stubGlobal('WebSocket', FinteSocket)
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      if (url === '/api/lettore') return risposta(stato())
      if (url.startsWith('/api/brani')) return risposta([BRANO])
      if (/^\/api\/(album|playlist|preferiti|soundboard)$/.test(url)) return risposta([])
      return risposta({})
    }),
  )
  Element.prototype.scrollTo = () => {}
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
  await act(async () => radice.render(<App />))
  await attendi()
  await invia(stato())
  await attendi()
  // la pagina dei brani, dove sta l'elenco
  await act(async () => {
    const voci = [...contenitore.querySelectorAll<HTMLButtonElement>('.sidebar .voce')]
    voci.find((b) => b.textContent === 'Brani')?.click()
  })
  await attendi()
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
  vi.unstubAllGlobals()
})

describe('App: la posizione cambia 20 volte al secondo', () => {
  it('con solo la posizione che cambia, l\'elenco dei brani non si ridisegna', async () => {
    expect(contenitore.querySelector('.vista h1')?.textContent).toBe('Brani')
    const prima = conteggio.elenco
    expect(prima).toBeGreaterThan(0)
    for (let i = 1; i <= 40; i++) await invia(stato({ posizione_s: 1 + i * 0.05 }))
    expect(conteggio.elenco).toBe(prima)
  })

  it('il tempo, il cursore della barra e la testina nella sezione seguono la posizione', async () => {
    expect(dellaBarra('.barra-posizione .tempo')?.textContent).toBe('0:01')
    await invia(stato({ posizione_s: 5 }))
    expect(dellaBarra('.barra-posizione .tempo')?.textContent).toBe('0:05')
    expect((dellaBarra('input[aria-label="Posizione nel brano"]') as HTMLInputElement).value).toBe('5')
    const testine = () => [...contenitore.querySelectorAll<HTMLElement>('.striscia .sezione')].map((s) => s.querySelector('.testina')?.getAttribute('style'))
    expect(testine()).toEqual(['left: 50%;', undefined])
    // entra nella sezione dopo: la testina passa lì
    await invia(stato({ posizione_s: 15 }))
    expect(testine()).toEqual([undefined, 'left: 50%;'])
  })

  it('con la sezione che cambia, la barra la evidenzia', async () => {
    const corrente = () => testo('.striscia .sezione.corrente .nome')
    expect(corrente()).toBe('INTRO')
    await invia(stato({ sezione: 1, posizione_s: 10.2 }))
    expect(corrente()).toBe('VERSE')
  })

  it('ogni stato del trasporto: in pausa il tempo resta e il play torna a Play', async () => {
    await invia(stato({ trasporto: 'pausa', posizione_s: 7 }))
    expect(dellaBarra('.barra-posizione .tempo')?.textContent).toBe('0:07')
    expect(dellaBarra('button.play')?.getAttribute('aria-label')).toBe('Play')
    await invia(stato({ trasporto: 'suona', posizione_s: 8 }))
    expect(dellaBarra('button.play')?.getAttribute('aria-label')).toBe('Pausa')
  })
})

describe('App: le scorciatoie standard, come Spotify', () => {
  type Premuto = { key: string; metaKey?: boolean; ctrlKey?: boolean; shiftKey?: boolean }
  const premi = (e: Premuto, bersaglio: EventTarget = document.body) =>
    act(() => {
      bersaglio.dispatchEvent(new KeyboardEvent('keydown', { ...e, bubbles: true, cancelable: true }))
    })
  /** Le richieste al lettore partite dal momento in cui si chiama `azzera`: [percorso, corpo]. */
  const chiamate = () =>
    vi
      .mocked(fetch)
      .mock.calls.filter(([url, init]) => String(url).startsWith('/api/lettore/') && init?.method === 'POST')
      .map(([url, init]) => [String(url).replace('/api/lettore/', ''), JSON.parse(String(init?.body))])
  const campoRicerca = () => contenitore.querySelector<HTMLInputElement>('input.ricerca')!

  beforeEach(() => {
    vi.mocked(fetch).mockClear()
  })

  it('Mod+→ e Mod+← cambiano brano, con Cmd (Mac) o Ctrl (Windows e Linux)', async () => {
    await premi({ key: 'ArrowRight', metaKey: true })
    await premi({ key: 'ArrowRight', ctrlKey: true })
    await premi({ key: 'ArrowLeft', metaKey: true })
    await premi({ key: 'ArrowLeft', ctrlKey: true })
    expect(chiamate().map(([percorso]) => percorso)).toEqual(['successivo', 'successivo', 'precedente', 'precedente'])
  })

  it('Mod+↑ e Mod+↓ muovono il volume come le frecce semplici', async () => {
    await premi({ key: 'ArrowUp', metaKey: true })
    await premi({ key: 'ArrowDown', ctrlKey: true })
    const [su, giu] = chiamate()
    expect(su[0]).toBe('volume')
    expect((su[1] as { volume: number }).volume).toBeCloseTo(0.85)
    expect((giu[1] as { volume: number }).volume).toBeCloseTo(0.75)
  })

  it('Mod+R gira la ripetizione: spenta, coda, brano, spenta', async () => {
    const dopo = async (ripeti: string) => {
      await invia(stato({ ripeti } as Partial<StatoLettore>))
      await premi({ key: 'r', metaKey: true })
    }
    await dopo('off')
    await dopo('queue')
    await dopo('track')
    expect(chiamate()).toEqual([
      ['ripeti', { modo: 'queue' }],
      ['ripeti', { modo: 'track' }],
      ['ripeti', { modo: 'off' }],
    ])
  })

  it('Mod+S accende e spegne la riproduzione casuale', async () => {
    await invia(stato({ casuale: false } as Partial<StatoLettore>))
    await premi({ key: 's', metaKey: true })
    await invia(stato({ casuale: true } as Partial<StatoLettore>))
    await premi({ key: 's', ctrlKey: true })
    expect(chiamate()).toEqual([
      ['casuale', { attivo: true }],
      ['casuale', { attivo: false }],
    ])
  })

  it('la S da sola resta la sezione successiva e non tocca lo shuffle', async () => {
    await premi({ key: 's' })
    expect(chiamate()).toEqual([['sezione-successiva', {}]])
  })

  it('Mod+F e Mod+L portano il cursore nella ricerca, anche da un altro campo che non sia di testo', async () => {
    expect(document.activeElement).not.toBe(campoRicerca())
    await premi({ key: 'f', metaKey: true })
    expect(document.activeElement).toBe(campoRicerca())
    campoRicerca().blur()
    await premi({ key: 'l', ctrlKey: true })
    expect(document.activeElement).toBe(campoRicerca())
    expect(chiamate()).toEqual([])
  })

  it('Maiusc+→ e Maiusc+← con un brano in adaptive cambiano sezione, come prima', async () => {
    await premi({ key: 'ArrowRight', shiftKey: true })
    await premi({ key: 'ArrowLeft', shiftKey: true })
    expect(chiamate()).toEqual([
      ['sezione-successiva', {}],
      ['sezione-precedente', {}],
    ])
  })

  it('Maiusc+→ e Maiusc+← con un brano normale saltano di 5 secondi', async () => {
    await invia(stato({ adaptive_attivo: false, modalita: 'plain', sezione: null, posizione_s: 30 }))
    await premi({ key: 'ArrowRight', shiftKey: true })
    await premi({ key: 'ArrowLeft', shiftKey: true })
    expect(chiamate()).toEqual([
      ['posizione', { secondi: 35 }],
      ['posizione', { secondi: 25 }],
    ])
  })

  it('il salto non esce dal brano e non parte senza un brano', async () => {
    await invia(stato({ adaptive_attivo: false, sezione: null, posizione_s: 2 }))
    await premi({ key: 'ArrowLeft', shiftKey: true })
    await invia(stato({ adaptive_attivo: false, sezione: null, posizione_s: 198 }))
    await premi({ key: 'ArrowRight', shiftKey: true })
    await invia(stato({ adaptive_attivo: false, sezione: null, brano: null }))
    await premi({ key: 'ArrowRight', shiftKey: true })
    expect(chiamate()).toEqual([
      ['posizione', { secondi: 0 }],
      ['posizione', { secondi: 200 }],
    ])
  })

  it('le frecce semplici restano il cambio sezione a fine giro e il volume', async () => {
    await premi({ key: 'ArrowRight' })
    await premi({ key: 'ArrowLeft' })
    await premi({ key: 'ArrowUp' })
    const [avanti, indietro, su] = chiamate()
    expect(avanti).toEqual(['sezione-successiva', { quando: 'fine' }])
    expect(indietro).toEqual(['sezione-precedente', { quando: 'fine' }])
    expect(su[0]).toBe('volume')
  })

  it('niente scatta mentre si scrive nella ricerca', async () => {
    const campo = campoRicerca()
    campo.focus()
    for (const e of [
      { key: 'ArrowRight', metaKey: true },
      { key: 'ArrowLeft', ctrlKey: true },
      { key: 'ArrowUp', metaKey: true },
      { key: 'r', metaKey: true },
      { key: 'ArrowRight', shiftKey: true },
      { key: 'l', ctrlKey: true },
    ]) {
      await premi(e, campo)
    }
    expect(chiamate()).toEqual([])
  })
})

describe('App: motore audio in errore', () => {
  const inErrore = () => stato({ motore: { stato: 'errore', messaggio: 'Pd è uscito' } })
  const chiamateRiavvio = () => vi.mocked(fetch).mock.calls.filter(([url]) => url === '/api/motore/riavvia')
  const ritorna = async () => {
    await act(async () => void window.dispatchEvent(new Event('focus')))
    await attendi()
  }

  it('al ritorno nella finestra riavvia da solo, una volta sola per errore', async () => {
    await invia(inErrore())
    expect(chiamateRiavvio()).toHaveLength(0)
    await ritorna()
    expect(chiamateRiavvio()).toHaveLength(1)
    expect(chiamateRiavvio()[0][1]).toMatchObject({ method: 'POST' })
    await ritorna()
    await ritorna()
    expect(chiamateRiavvio()).toHaveLength(1)
  })

  it('il banner dice che il riavvio automatico è già stato provato', async () => {
    await invia(inErrore())
    expect(testo('.banner.errore')).not.toContain('già provato')
    await ritorna()
    expect(testo('.banner.errore')).toContain('già provato')
  })

  it('con il motore attivo il ritorno nella finestra non riavvia niente', async () => {
    await ritorna()
    expect(chiamateRiavvio()).toHaveLength(0)
  })
})

describe('App: clic sulle sezioni, come le frecce', () => {
  const sceltaSezione = () =>
    vi
      .mocked(fetch)
      .mock.calls.filter(([url, init]) => String(url) === '/api/lettore/sezione' && init?.method === 'POST')
      .map(([, init]) => JSON.parse(String(init?.body)))
  const clicSezione = (nome: string, mod: { shiftKey?: boolean; metaKey?: boolean } = {}) =>
    act(() => {
      const sezioni = [...contenitore.querySelectorAll<HTMLButtonElement>('.player-bar .striscia .sezione')]
      sezioni.find((b) => b.querySelector('.nome')?.textContent === nome)?.dispatchEvent(new MouseEvent('click', { ...mod, bubbles: true }))
    })

  it('clic semplice: alla fine della sezione; Maiusc+clic: al prossimo giro, come Maiusc+→', async () => {
    vi.mocked(fetch).mockClear()
    await clicSezione('VERSE')
    await clicSezione('VERSE', { shiftKey: true })
    await clicSezione('VERSE', { metaKey: true })
    expect(sceltaSezione()).toEqual([
      { indice: 1, quando: 'fine' },
      { indice: 1, quando: 'giro' },
      { indice: 1, quando: 'fine' },
    ])
  })
})
