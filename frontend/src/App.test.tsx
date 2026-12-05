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
