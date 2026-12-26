// @vitest-environment jsdom
import { act, createRef } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Scheda } from '../lib/editor'
import { SheetEditor, type SalvaScheda } from './SheetEditor'

const SCHEDA = {
  versione_formato: 2,
  file: 'a.mp3',
  titolo: 'Brano A',
  durata_s: 20,
  fine_s: 20,
  griglia: null,
  dissolvenze_ms: { salto: 10, loop: 30 },
  giro_battute: 4,
  sezioni: [{ nome: 'INTRO', inizio_s: 0, pre_s: null, a_fine: 'loop' }],
  note: '',
} as unknown as Scheda

const risposta = (corpo: unknown, intestazioni: Record<string, string> = {}) =>
  Promise.resolve({ ok: true, status: 200, headers: new Headers(intestazioni), json: () => Promise.resolve(corpo) } as Response)

let radice: Root
let contenitore: HTMLElement

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  // jsdom non ha ResizeObserver: all'onda basta che esista
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init?: RequestInit) => {
      if (url.includes('/forma-onda')) return risposta({ punti_al_secondo: 10, picchi: [] })
      // nessuna scheda salvata: l'editor parte da una nuova, già da salvare
      if (url === '/api/schede/a' && !init?.method) return Promise.resolve({ ok: false, status: 404 } as Response)
      if (url.startsWith('/api/schede/a')) return risposta(SCHEDA)
      return risposta({})
    }),
  )
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
  vi.unstubAllGlobals()
})

const montaEditor = async (
  extra: { salvataggio?: React.Ref<SalvaScheda>; onSalvata?: () => void; azione?: () => void; avviso?: (testo: string) => void } = {},
) => {
  await act(async () =>
    radice.render(
      <SheetEditor
        branoId="a"
        stato={{ brano: null, trasporto: 'fermo', sezioni: [], griglia: null, clic: { acceso: false, volume: 1, suono: 'legno' } } as never}
        azione={() => {}}
        avviso={() => {}}
        onSporco={() => {}}
        onChiudi={() => {}}
        onScorciatoie={() => {}}
        attivo
        tasti={createRef()}
        {...extra}
      />,
    ),
  )
  await act(async () => void (await new Promise((r) => setTimeout(r, 0))))
}

describe('SheetEditor: salvataggio', () => {
  it('dopo un salvataggio riuscito avvisa chi tiene gli elenchi dei brani', async () => {
    const salvataggio = createRef<SalvaScheda>()
    const onSalvata = vi.fn()
    await montaEditor({ salvataggio, onSalvata })
    let salvata = false
    await act(async () => {
      salvata = (await salvataggio.current?.()) ?? false
    })
    expect(salvata).toBe(true)
    expect(onSalvata).toHaveBeenCalledTimes(1)
  })
})

describe('SheetEditor: pannelli della testata', () => {
  const pulsante = () => contenitore.querySelector<HTMLButtonElement>('button[aria-label="Guida al tempo"]')!
  const pannello = () => contenitore.querySelector('.pannello-guida')
  const apri = () => act(async () => void pulsante().click())
  const premi = (el: Element) =>
    act(async () => void el.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })))

  it('un clic fuori dal pannello lo chiude', async () => {
    await montaEditor()
    await apri()
    expect(pannello()).not.toBeNull()

    await premi(contenitore.querySelector('table.sezioni-editor')!)

    expect(pannello()).toBeNull()
  })

  it('Esc lo chiude', async () => {
    await montaEditor()
    await apri()

    await act(async () => void document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))

    expect(pannello()).toBeNull()
  })

  it('un clic dentro il pannello, o sul suo pulsante, non lo chiude da fuori', async () => {
    await montaEditor()
    await apri()

    await premi(pannello()!)
    expect(pannello()).not.toBeNull()

    // il pulsante lo chiude con il suo clic, non due volte (fuori e poi di nuovo dentro)
    await premi(pulsante())
    expect(pannello()).not.toBeNull()
    await apri()
    expect(pannello()).toBeNull()
  })
})

describe('SheetEditor: ascolto di una sezione', () => {
  it('il play sta a sinistra del nome, non tra le azioni in fondo alla riga', async () => {
    await montaEditor()
    const riga = contenitore.querySelector('table.sezioni-editor tbody tr')!
    const play = riga.querySelector('button[aria-label="Ascolta INTRO"]')
    expect(play?.closest('td')).toBe(riga.querySelector('td:first-child'))
    expect(riga.querySelector('td.azioni button[aria-label="Ascolta INTRO"]')).toBeNull()
  })
})

describe('SheetEditor: segnaposti delle sezioni sull\'onda', () => {
  const DUE_SEZIONI = {
    ...(SCHEDA as unknown as Record<string, unknown>),
    sezioni: [
      { nome: 'INTRO', inizio_s: 0, pre_s: null, a_fine: 'loop' },
      { nome: 'VERSE', inizio_s: 5, pre_s: null, a_fine: 'loop' },
    ],
  }

  const montaConDueSezioni = async (scheda: unknown = DUE_SEZIONI) => {
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string) => {
        if (url.includes('/forma-onda')) return risposta({ punti_al_secondo: 10, picchi: [] })
        if (url.startsWith('/api/schede/a')) return risposta(scheda)
        return risposta({})
      }),
    )
    // jsdom non ha la cattura del puntatore: il gesto di trascinamento ci passa
    Element.prototype.setPointerCapture = vi.fn()
    const azione = vi.fn()
    await montaEditor({ azione })
    return azione
  }

  afterEach(() => {
    delete (Element.prototype as { setPointerCapture?: unknown }).setPointerCapture
  })

  const segnaposto = (nome: string) => contenitore.querySelector<HTMLElement>(`.segnaposto[aria-label="Inizio di ${nome}"]`)!
  const evento = (tipo: string, extra: MouseEventInit = {}) => new MouseEvent(tipo, { bubbles: true, cancelable: true, ...extra })

  it('doppio clic sul segnaposto: suona dall\'inizio della sezione', async () => {
    const azione = await montaConDueSezioni()
    // con il puntatore catturato dal segnaposto, il browser manda il doppio clic al segnaposto, non al nome
    await act(async () => void segnaposto('VERSE').dispatchEvent(evento('dblclick')))
    expect(azione).toHaveBeenCalledWith('suona-da', { id: 'a', secondi: 5 })
  })

  it('doppio clic sul nome della sezione: suona dall\'inizio, non apre la rinomina', async () => {
    const azione = await montaConDueSezioni()
    const nome = segnaposto('VERSE').querySelector('.bandierina')!
    await act(async () => void nome.dispatchEvent(evento('dblclick')))
    expect(azione).toHaveBeenCalledWith('suona-da', { id: 'a', secondi: 5 })
    expect(contenitore.querySelector('input[aria-label^="Nuovo nome di"]')).toBeNull()
  })

  it('con la griglia, suona dall\'inizio esatto della sezione anche se non cade su una battuta', async () => {
    // 120 BPM, primo uno a 0,5 s: le battute cadono a 0,5 + 2n, e 5,3 s è lontano da tutte
    const griglia = { prima_battuta_s: 0.5, marcatori: [{ battuta: 0, bpm: 120, battiti: 4, graduale: false }] }
    const azione = await montaConDueSezioni({
      ...DUE_SEZIONI,
      griglia,
      sezioni: [DUE_SEZIONI.sezioni[0], { ...DUE_SEZIONI.sezioni[1], inizio_s: 5.3 }],
    })
    await act(async () => void segnaposto('VERSE').dispatchEvent(evento('dblclick')))
    expect(azione).toHaveBeenCalledWith('suona-da', { id: 'a', secondi: 5.3 })
  })

  it('il doppio clic non sposta il segnaposto', async () => {
    await montaConDueSezioni()
    const sp = segnaposto('VERSE')
    await act(async () => {
      sp.dispatchEvent(evento('pointerdown', { button: 0, clientX: 50 }))
      sp.dispatchEvent(evento('pointerup', { button: 0, clientX: 50 }))
      sp.dispatchEvent(evento('dblclick', { clientX: 50 }))
    })
    expect(segnaposto('VERSE').getAttribute('aria-valuenow')).toBe('5')
  })

  it('tasto destro sul segnaposto: «Rinomina» apre il campo del nome di quella sezione', async () => {
    await montaConDueSezioni()
    await act(async () => void segnaposto('VERSE').dispatchEvent(evento('contextmenu', { clientX: 60, clientY: 60 })))
    const voce = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((v) => v.textContent?.startsWith('Rinomina'))
    expect(voce).toBeDefined()
    await act(async () => void voce!.click())
    const campo = contenitore.querySelector<HTMLInputElement>('input[aria-label^="Nuovo nome di"]')
    expect(campo?.getAttribute('aria-label')).toBe('Nuovo nome di VERSE')
  })

  it('tasto destro su un punto vuoto dell\'onda: niente «Rinomina»', async () => {
    await montaConDueSezioni()
    await act(async () => void contenitore.querySelector('.onda-piano')!.dispatchEvent(evento('contextmenu', { clientX: 60, clientY: 60 })))
    const voci = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].map((v) => v.textContent)
    expect(voci.length).toBeGreaterThan(0)
    expect(voci.some((v) => v?.startsWith('Rinomina'))).toBe(false)
  })
})

describe('SheetEditor: scheda cambiata da fuori', () => {
  const GRIGLIA = { prima_battuta_s: 0, marcatori: [{ battuta: 0, bpm: 120, battiti: 4, graduale: false }] }
  const SALVATA = { ...(SCHEDA as unknown as Record<string, unknown>), griglia: GRIGLIA }
  let server: Record<string, unknown>
  let chiamateScheda: number
  // quante volte il server ha salvato la scheda: ogni PUT la dice nell'intestazione, come il vero server
  let revisioneServer: number
  let fetchServer: (url: string, init?: RequestInit) => Promise<Response>
  let tasti: React.RefObject<((e: KeyboardEvent) => boolean) | null>
  let salvataggio: React.RefObject<SalvaScheda | null>

  // come nell'App: un `avviso` che cambia a ogni render farebbe rileggere la scheda (uno per test)
  let avviso = vi.fn()
  const vista = (revisioni: Record<string, number>) =>
    ({ brano: null, trasporto: 'fermo', sezioni: [], griglia: null, clic: { acceso: false, volume: 1, suono: 'legno' }, revisioni_schede: revisioni }) as never

  const render = (revisioni: Record<string, number>) =>
    act(async () => {
      radice.render(
        <SheetEditor
          branoId="a"
          stato={vista(revisioni)}
          azione={() => {}}
          avviso={avviso}
          onSporco={() => {}}
          onChiudi={() => {}}
          onScorciatoie={() => {}}
          attivo
          tasti={tasti}
          salvataggio={salvataggio}
        />,
      )
      await new Promise((r) => setTimeout(r, 0))
    })

  beforeEach(() => {
    avviso = vi.fn()
    server = { ...SALVATA }
    chiamateScheda = 0
    revisioneServer = 0
    tasti = createRef()
    salvataggio = createRef()
    fetchServer = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes('/forma-onda')) return risposta({ punti_al_secondo: 10, picchi: [] })
      if (url === '/api/schede/a' && init?.method === 'PUT') {
        // il server può normalizzare la scheda: quella salvata non è identica alla bozza inviata
        server = { ...JSON.parse(init.body as string), note: 'normalizzata dal server' }
        revisioneServer += 1
        return risposta(server, { 'X-Revisione-Scheda': String(revisioneServer) })
      }
      if (url === '/api/schede/a') {
        chiamateScheda += 1
        return risposta(server)
      }
      return risposta({})
    })
    vi.stubGlobal('fetch', fetchServer)
  })

  const titolo = () => contenitore.querySelector('h1')!.textContent
  const nonSalvata = () => contenitore.querySelector('.non-salvata') !== null
  const griglia = () => (contenitore.querySelector('.interruttore input') as HTMLInputElement).checked
  const annullaConTasto = () =>
    act(async () => void tasti.current!({ key: 'z', ctrlKey: true, target: document.body } as unknown as KeyboardEvent))
  const spegniGriglia = () =>
    act(async () => void contenitore.querySelector<HTMLInputElement>('.interruttore input')!.click())
  const registro = async () => {
    await act(async () => void contenitore.querySelector<HTMLButtonElement>('button[aria-label="Registro delle modifiche"]')!.click())
    return [...contenitore.querySelectorAll('.registro li')].map((li) => li.textContent)
  }

  it('senza modifiche non salvate: la scheda nuova è una voce, e Ctrl+Z torna alla vecchia', async () => {
    await render({})
    expect(titolo()).toBe('Brano A')

    server = { ...SALVATA, titolo: 'Brano A, corretto da fuori' }
    await render({ a: 1 })

    expect(titolo()).toBe('Brano A, corretto da fuori')
    expect(nonSalvata()).toBe(false)
    expect(await registro()).toEqual(['Scheda aperta', 'Scheda cambiata da fuori'])
    await annullaConTasto()
    expect(titolo()).toBe('Brano A')
  })

  it('con modifiche non salvate: Ctrl+Z riporta alla bozza di prima, il secondo alla scheda salvata', async () => {
    await render({})
    await spegniGriglia()
    expect(nonSalvata()).toBe(true)

    server = { ...SALVATA, titolo: 'Da fuori' }
    await render({ a: 1 })
    expect(titolo()).toBe('Da fuori')
    expect(nonSalvata()).toBe(false)

    await annullaConTasto()
    expect(titolo()).toBe('Brano A')
    expect(nonSalvata()).toBe(true)
    expect(griglia()).toBe(false)

    // la scheda di prima, che ora differisce da quella sul server: si può salvare per riprenderla
    await annullaConTasto()
    expect(griglia()).toBe(true)
    expect(titolo()).toBe('Brano A')
    expect(nonSalvata()).toBe(true)
  })

  it('il proprio salvataggio non aggiunge una voce, nemmeno se la revisione arriva prima della risposta', async () => {
    await render({})
    await spegniGriglia()
    const prima = chiamateScheda
    // il messaggio del WebSocket arriva mentre il salvataggio è ancora in corso
    const fetchBase = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>
    let rispondi = () => {}
    vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
      if (init?.method !== 'PUT') return fetchBase(url, init)
      // il server ha già salvato, ma la risposta resta in sospeso finché il test non la lascia andare
      const fatto = fetchBase(url, init)
      return new Promise<Response>((r) => (rispondi = () => r(fatto)))
    })
    let esito: Promise<boolean> = Promise.resolve(false)
    await act(async () => void (esito = salvataggio.current!()))
    await render({ a: 1 })
    await act(async () => {
      rispondi()
      await esito
    })
    await act(async () => void (await new Promise((r) => setTimeout(r, 0))))

    expect(chiamateScheda).toBe(prima)
    expect(await registro()).toEqual(['Scheda aperta', 'Griglia spenta', 'Scheda salvata'])
    expect(nonSalvata()).toBe(false)
  })

  // il PUT del server parte subito, ma la risposta resta in sospeso finché il test non la lascia andare
  const salvataggioInSospeso = () => {
    const lascia = { risposta: () => {} }
    vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
      if (init?.method !== 'PUT') return fetchServer(url, init)
      const fatto = fetchServer(url, init)
      return new Promise<Response>((r) => (lascia.risposta = () => r(fatto)))
    })
    return lascia
  }
  // restituisce chi attende l'esito: una promessa restituita direttamente sarebbe attesa subito
  const salvaOra = async () => {
    let esito: Promise<boolean> = Promise.resolve(false)
    await act(async () => void (esito = salvataggio.current!()))
    return () => esito
  }
  const attendi = () => act(async () => void (await new Promise((r) => setTimeout(r, 0))))
  const avvisiDaFuori = () => avviso.mock.calls.map(([testo]) => testo).filter((testo) => testo.includes('da fuori'))

  it('il proprio salvataggio, con la revisione che arriva dopo la risposta: nessuna rilettura', async () => {
    await render({})
    await spegniGriglia()
    const prima = chiamateScheda
    await act(async () => void (await salvataggio.current!()))
    await render({ a: 1 })
    await attendi()

    expect(chiamateScheda).toBe(prima)
    expect(await registro()).toEqual(['Scheda aperta', 'Griglia spenta', 'Scheda salvata'])
    expect(avvisiDaFuori()).toEqual([])
  })

  it('due salvataggi ravvicinati, con le revisioni che arrivano prima delle risposte: nessuna rilettura', async () => {
    await render({})
    await spegniGriglia()
    const prima = chiamateScheda
    const primo = salvataggioInSospeso()
    const esitoPrimo = await salvaOra()
    await render({ a: 1 })
    await act(async () => {
      primo.risposta()
      await esitoPrimo()
    })
    await spegniGriglia()
    const secondo = salvataggioInSospeso()
    const esitoSecondo = await salvaOra()
    await render({ a: 2 })
    await act(async () => {
      secondo.risposta()
      await esitoSecondo()
    })
    await attendi()

    expect(chiamateScheda).toBe(prima)
    expect(await registro()).not.toContain('Scheda cambiata da fuori')
    expect(avvisiDaFuori()).toEqual([])
    expect(nonSalvata()).toBe(false)
  })

  it('un salvataggio da fuori dopo il proprio: una sola rilettura, e la scheda nuova entra nel registro', async () => {
    await render({})
    await spegniGriglia()
    await act(async () => void (await salvataggio.current!()))
    await render({ a: 1 })
    const prima = chiamateScheda

    server = { ...SALVATA, titolo: 'Da fuori dopo il mio' }
    await render({ a: 2 })
    await attendi()

    expect(chiamateScheda).toBe(prima + 1)
    expect(titolo()).toBe('Da fuori dopo il mio')
    expect(await registro()).toEqual(['Scheda aperta', 'Griglia spenta', 'Scheda salvata', 'Scheda cambiata da fuori'])
  })

  it('un salvataggio da fuori mentre il proprio è in corso: la revisione più alta fa rileggere una volta', async () => {
    await render({})
    await spegniGriglia()
    const prima = chiamateScheda
    const proprio = salvataggioInSospeso()
    const esito = await salvaOra()
    // il server ha già salvato il mio (revisione 1) e poi un altro (revisione 2)
    server = { ...SALVATA, titolo: 'Da fuori durante il mio' }
    await render({ a: 2 })
    await act(async () => {
      proprio.risposta()
      await esito()
    })
    await attendi()

    expect(chiamateScheda).toBe(prima + 1)
    expect(titolo()).toBe('Da fuori durante il mio')
  })

  it('un salvataggio da fuori senza differenze non aggiunge niente', async () => {
    await render({})
    await render({ a: 1 })
    expect(await registro()).toEqual(['Scheda aperta'])
  })

  it('la scheda di un altro brano cambiata: l\'editor non la rilegge', async () => {
    await render({})
    const prima = chiamateScheda
    server = { ...SALVATA, titolo: 'Altro' }
    await render({ b: 3 })
    expect(chiamateScheda).toBe(prima)
    expect(titolo()).toBe('Brano A')
  })

  it('senza revisioni nuove, un nuovo messaggio del lettore non rilegge la scheda', async () => {
    await render({ a: 2 })
    const prima = chiamateScheda
    await render({ a: 2, b: 1 })
    expect(chiamateScheda).toBe(prima)
  })
})

describe('SheetEditor: «Analizza il brano»', () => {
  const GRIGLIA = { marcatori: [{ battuta: 0, bpm: 120, battiti: 4, graduale: false }], prima_battuta_s: 0.5 }
  const GRIGLIA_NUOVA = { marcatori: [{ battuta: 0, bpm: 121, battiti: 4, graduale: false }], prima_battuta_s: 0.7 }
  const SEZIONI_UTENTE = [
    { nome: 'INTRO', inizio_s: 0.5, pre_s: 0, a_fine: 'loop' },
    { nome: 'Ritornello', inizio_s: 5.5, pre_s: null, a_fine: 'prosegui', giro_battute: 2 },
  ]
  const PROPRIA = { ...(SCHEDA as unknown as Record<string, unknown>), griglia: GRIGLIA, sezioni: SEZIONI_UTENTE }
  const BOZZA = {
    ...(SCHEDA as unknown as Record<string, unknown>),
    griglia: GRIGLIA_NUOVA,
    sezioni: [
      { nome: 'INTRO', inizio_s: 0.7, pre_s: 0, a_fine: 'loop' },
      { nome: 'A', inizio_s: 9.7, pre_s: null, a_fine: 'loop' },
      { nome: 'B', inizio_s: 14.7, pre_s: null, a_fine: 'loop' },
    ],
  }

  let analisi: { scheda: unknown; sospetti: unknown[] }
  let richieste: { url: string; init?: RequestInit }[]
  let salvate: unknown[]

  // la scheda in disco è `salvata`; l'analisi risponde con `analisi`
  const preparaServer = (salvata: unknown) => {
    richieste = []
    salvate = []
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string, init?: RequestInit) => {
        if (url.includes('/forma-onda')) return risposta({ punti_al_secondo: 10, picchi: [] })
        if (url.endsWith('/analizza')) {
          richieste.push({ url, init })
          return risposta(analisi)
        }
        if (url.startsWith('/api/schede/a') && init?.method === 'PUT') {
          salvate.push(JSON.parse(init.body as string))
          return risposta(salvate[salvate.length - 1])
        }
        if (url.startsWith('/api/schede/a')) return risposta(salvata)
        return risposta({})
      }),
    )
  }

  const analizzaIlBrano = async () => {
    const bottone = contenitore.querySelector<HTMLButtonElement>('button[title="Propone griglia e sezioni dall\'audio"]')!
    await act(async () => bottone.click())
    await act(async () => void (await new Promise((r) => setTimeout(r, 0))))
  }

  const salva = async (salvataggio: React.RefObject<SalvaScheda | null>) => {
    await act(async () => void (await salvataggio.current?.()))
    return salvate[salvate.length - 1] as { griglia: unknown; sezioni: { nome: string; inizio_s: number; giro_battute?: number }[] }
  }

  it('con sezioni proprie manda griglia e sezioni, e le sezioni restano (spostate) con la griglia nuova', async () => {
    analisi = {
      scheda: { ...PROPRIA, griglia: GRIGLIA_NUOVA, sezioni: SEZIONI_UTENTE.map((s) => ({ ...s, inizio_s: s.inizio_s + 0.2 })) },
      sospetti: [],
    }
    preparaServer(PROPRIA)
    const avviso = vi.fn()
    const salvataggio = createRef<SalvaScheda>()
    await montaEditor({ avviso, salvataggio })

    await analizzaIlBrano()

    expect(richieste).toHaveLength(1)
    expect(JSON.parse(richieste[0].init?.body as string)).toEqual({ griglia: GRIGLIA, sezioni: SEZIONI_UTENTE })
    expect(avviso).toHaveBeenLastCalledWith(expect.stringContaining('Griglia ritoccata dove i colpi la smentiscono'))
    const salvata = await salva(salvataggio)
    expect(salvata.griglia).toEqual(GRIGLIA_NUOVA)
    expect(salvata.sezioni.map((s) => [s.nome, s.inizio_s, s.giro_battute])).toEqual([
      ['INTRO', 0.7, undefined],
      ['Ritornello', 5.7, 2],
    ])
  })

  it('con sezioni proprie e griglia che regge lo dice, senza far credere a un ritocco', async () => {
    analisi = { scheda: PROPRIA, sospetti: [] }
    preparaServer(PROPRIA)
    const avviso = vi.fn()
    await montaEditor({ avviso })

    await analizzaIlBrano()

    expect(avviso).toHaveBeenLastCalledWith(expect.stringContaining('La tua griglia regge'))
  })

  it('con sezioni proprie ma senza griglia manda solo le sezioni', async () => {
    analisi = { scheda: { ...PROPRIA, griglia: GRIGLIA_NUOVA }, sospetti: [] }
    preparaServer({ ...PROPRIA, griglia: null })
    const avviso = vi.fn()
    await montaEditor({ avviso })

    await analizzaIlBrano()

    expect(JSON.parse(richieste[0].init?.body as string)).toEqual({ sezioni: SEZIONI_UTENTE })
    expect(avviso).toHaveBeenLastCalledWith(expect.stringContaining('Griglia fatta sulle tue sezioni'))
  })

  it('senza sezioni proprie chiede la bozza e la prende tutta, come prima', async () => {
    analisi = { scheda: BOZZA, sospetti: [] }
    preparaServer(SCHEDA)
    const avviso = vi.fn()
    const salvataggio = createRef<SalvaScheda>()
    await montaEditor({ avviso, salvataggio })

    await analizzaIlBrano()

    expect(richieste[0].init?.body).toBeUndefined()
    expect(avviso).toHaveBeenLastCalledWith(expect.stringContaining('Bozza dell\'analisi pronta'))
    const salvata = await salva(salvataggio)
    expect(salvata.sezioni.map((s) => s.nome)).toEqual(['INTRO', 'A', 'B'])
  })
})
