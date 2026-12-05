import { describe, expect, it, vi } from 'vitest'
import type { StatoLettore } from '../api'
import { creaPlayerStore } from './player-store'

const messaggio = (extra: Partial<StatoLettore> = {}): StatoLettore =>
  ({
    trasporto: 'suona',
    modalita: 'adaptive',
    adaptive_attivo: true,
    brano: { id: 'a', titolo: 'A', artista: 'X', album: 'Y', durata_s: 200, ha_scheda: true },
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
    coda: [{ id: 'a', titolo: 'A', artista: 'X', durata_s: 200 }],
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

// ogni messaggio arriva da JSON.parse: oggetti nuovi anche se il contenuto è lo stesso
const arrivo = (m: StatoLettore) => JSON.parse(JSON.stringify(m)) as StatoLettore

describe('creaPlayerStore', () => {
  it('parte vuoto, a posizione 0', () => {
    const store = creaPlayerStore()
    expect(store.stato()).toBeNull()
    expect(store.posizione()).toBe(0)
  })

  it('il primo messaggio dà lo stato, senza la posizione, e la posizione', () => {
    const store = creaPlayerStore()
    store.applica(arrivo(messaggio({ posizione_s: 4.5 })))
    expect(store.stato()?.brano?.id).toBe('a')
    expect(store.stato()).not.toHaveProperty('posizione_s')
    expect(store.posizione()).toBe(4.5)
  })

  it('un messaggio di sola posizione non cambia lo stato né avvisa chi lo segue', () => {
    const store = creaPlayerStore()
    const sullo = vi.fn()
    const sulla = vi.fn()
    store.applica(arrivo(messaggio()))
    const prima = store.stato()
    store.iscriviStato(sullo)
    store.iscriviPosizione(sulla)
    for (let i = 1; i <= 20; i++) store.applica(arrivo(messaggio({ posizione_s: 1 + i * 0.05 })))
    expect(store.stato()).toBe(prima)
    expect(sullo).not.toHaveBeenCalled()
    expect(sulla).toHaveBeenCalledTimes(20)
    expect(store.posizione()).toBeCloseTo(2)
  })

  it('un messaggio identico non avvisa nessuno', () => {
    const store = creaPlayerStore()
    store.applica(arrivo(messaggio()))
    const sullo = vi.fn()
    const sulla = vi.fn()
    store.iscriviStato(sullo)
    store.iscriviPosizione(sulla)
    store.applica(arrivo(messaggio()))
    expect(sullo).not.toHaveBeenCalled()
    expect(sulla).not.toHaveBeenCalled()
  })

  it('cambiando sezione cambia lo stato e restano uguali i pezzi che non sono cambiati', () => {
    const store = creaPlayerStore()
    store.applica(arrivo(messaggio()))
    const prima = store.stato()!
    const sullo = vi.fn()
    store.iscriviStato(sullo)
    store.applica(arrivo(messaggio({ sezione: 1, posizione_s: 10.1 })))
    const dopo = store.stato()!
    expect(dopo).not.toBe(prima)
    expect(dopo.sezione).toBe(1)
    expect(sullo).toHaveBeenCalledTimes(1)
    expect(dopo.coda).toBe(prima.coda)
    expect(dopo.sezioni).toBe(prima.sezioni)
    expect(dopo.soundboard).toBe(prima.soundboard)
  })

  it('chi smette di seguire non viene più avvisato', () => {
    const store = creaPlayerStore()
    store.applica(arrivo(messaggio()))
    const sulla = vi.fn()
    const smetti = store.iscriviPosizione(sulla)
    smetti()
    store.applica(arrivo(messaggio({ posizione_s: 3 })))
    expect(sulla).not.toHaveBeenCalled()
  })

  it('un messaggio che cambia stato e posizione avvisa a stato già coerente', () => {
    const store = creaPlayerStore()
    store.applica(arrivo(messaggio()))
    const visto: [number | null | undefined, number][] = []
    store.iscriviStato(() => visto.push([store.stato()?.sezione, store.posizione()]))
    store.applica(arrivo(messaggio({ sezione: 1, posizione_s: 10 })))
    expect(visto).toEqual([[1, 10]])
  })
})
