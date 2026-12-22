import { describe, expect, it, vi } from 'vitest'
import { annulla, corrente, fai, inizia } from './cronologia'
import type { Scheda } from './editor'
import { battutaPresa, eClicSinistro, gestoBattuta, gestoOnda, gestoStriscia, marcatoreAl, seguiTrascinamento, tastoSceglieMarcatore, type OpzioniGestoBattuta, type OpzioniGestoOnda } from './gesti-battuta'
import { fissa, inizioBattuta, spostaBattuta, stiraFinoA, type Griglia } from './tempo'

// 120 BPM in 4/4: battuta di 2 s; a 40 px al secondo ogni battuta sta su 80 px
const PXS = 40
const g: Griglia = fissa(120, 0, 4)
const tempoDa = (x: number) => x / PXS

const opzioni = (extra: Partial<OpzioniGestoBattuta> = {}) => {
  const sposta = vi.fn()
  const scegli = vi.fn()
  const togli = vi.fn()
  const tratto = vi.fn()
  const stira = vi.fn()
  const o: OpzioniGestoBattuta = {
    griglia: g,
    battuta: 2,
    xPartenza: 4 * PXS,
    alt: false,
    tempoDa,
    sposta,
    stira,
    scegli,
    togli,
    tratto,
    ...extra,
  }
  return { o, sposta, stira, scegli, togli, tratto }
}

describe('un clic sulla linea di una battuta', () => {
  it('senza muovere il mouse non sposta niente', () => {
    const { o, sposta } = opzioni()
    const gesto = gestoBattuta(o)
    gesto.rilascia()
    expect(sposta).not.toHaveBeenCalled()
  })

  it('con un tremolio sotto i 3 px non sposta niente', () => {
    const { o, sposta } = opzioni()
    const gesto = gestoBattuta(o)
    gesto.muovi(4 * PXS + 1, false)
    gesto.muovi(4 * PXS - 2, false)
    gesto.rilascia()
    expect(sposta).not.toHaveBeenCalled()
  })

  it('da 3 px in poi è un trascinamento e segue il puntatore', () => {
    const { o, sposta } = opzioni()
    const gesto = gestoBattuta(o)
    gesto.muovi(4 * PXS + 3, true)
    expect(sposta).toHaveBeenLastCalledWith(2, (4 * PXS + 3) / PXS, true)
    // tornando al punto di partenza si resta in trascinamento
    gesto.muovi(4 * PXS, false)
    expect(sposta).toHaveBeenLastCalledWith(2, 4, false)
  })

  it('nella cronologia un clic non lascia nessuna voce, un trascinamento una sola', () => {
    const scheda = { griglia: g } as unknown as Scheda
    let c = inizia(scheda)
    const presa = corrente(c).griglia as Griglia
    const sposta = (n: number, t: number, sola: boolean) => {
      c = fai(c, { ...corrente(c), griglia: spostaBattuta(presa, n, t, sola) }, `Spostata la battuta ${n}`, 'battuta-1')
    }
    const { o } = opzioni({ sposta })
    gestoBattuta(o).rilascia()
    expect(c.voci).toHaveLength(1)

    const gesto = gestoBattuta(o)
    gesto.muovi(4 * PXS + 10, false)
    gesto.muovi(4 * PXS + 20, false)
    gesto.rilascia()
    expect(c.voci).toHaveLength(2)
    expect(corrente(annulla(c)).griglia).toBe(presa)
  })
})

describe('un clic sul rombo di un marcatore', () => {
  const conMarcatore: Griglia = { ...g, marcatori: [...g.marcatori, { battuta: 2, bpm: 90, battiti: 4, graduale: false }] }

  it('lo sceglie; sulla linea di una battuta senza marcatore non sceglie niente', () => {
    const a = opzioni({ griglia: conMarcatore })
    gestoBattuta(a.o).rilascia()
    expect(a.scegli).toHaveBeenCalledWith(2)
    expect(a.togli).not.toHaveBeenCalled()

    const b = opzioni({ griglia: g })
    gestoBattuta(b.o).rilascia()
    expect(b.scegli).toHaveBeenCalledWith(null)
  })

  it('con Alt lo toglie subito, senza sceglierlo', () => {
    const { o, scegli, togli } = opzioni({ griglia: conMarcatore, alt: true })
    gestoBattuta(o).rilascia()
    expect(togli).toHaveBeenCalledWith(2)
    expect(scegli).not.toHaveBeenCalled()
  })

  it('con Alt il primo marcatore non si toglie', () => {
    const { o, togli } = opzioni({ griglia: conMarcatore, battuta: 0, alt: true })
    gestoBattuta(o).rilascia()
    expect(togli).not.toHaveBeenCalled()
  })

  it('con Alt e trascinando sposta solo lei: non toglie e non sceglie', () => {
    const { o, sposta, scegli, togli } = opzioni({ griglia: conMarcatore, alt: true })
    const gesto = gestoBattuta(o)
    gesto.muovi(4 * PXS + 10, true)
    gesto.rilascia()
    expect(sposta).toHaveBeenCalledWith(2, 4.25, true)
    expect(togli).not.toHaveBeenCalled()
    expect(scegli).not.toHaveBeenCalled()
  })

  it('trascinandolo stira il tratto fino a lui, senza spostare le linee', () => {
    const { o, sposta, stira, scegli } = opzioni({ griglia: conMarcatore })
    const gesto = gestoBattuta(o)
    gesto.muovi(4 * PXS + 2, false)
    expect(stira).not.toHaveBeenCalled()
    gesto.muovi(4 * PXS + 10, false)
    expect(stira).toHaveBeenLastCalledWith(2, 4.25)
    gesto.muovi(4 * PXS - 20, false)
    expect(stira).toHaveBeenLastCalledWith(2, 3.5)
    gesto.rilascia()
    expect(sposta).not.toHaveBeenCalled()
    expect(scegli).not.toHaveBeenCalled()
  })

  it('il primo marcatore trascinato sposta tutta la griglia, come prima', () => {
    const { o, sposta, stira } = opzioni({ griglia: conMarcatore, battuta: 0, xPartenza: 0 })
    gestoBattuta(o).muovi(10, false)
    expect(stira).not.toHaveBeenCalled()
    expect(sposta).toHaveBeenCalledWith(0, 0.25, false)
  })

  it('nella cronologia un trascinamento del rombo è una sola voce e Cmd+Z la annulla', () => {
    const scheda = { griglia: conMarcatore } as unknown as Scheda
    let c = inizia(scheda)
    const presa = corrente(c).griglia as Griglia
    const stira = (n: number, t: number) => {
      c = fai(c, { ...corrente(c), griglia: stiraFinoA(presa, n, t) }, `Stirata la battuta ${n}`, 'battuta-1')
    }
    const { o } = opzioni({ griglia: conMarcatore, stira })
    const gesto = gestoBattuta(o)
    gesto.muovi(4 * PXS + 10, false)
    gesto.muovi(4 * PXS + 30, false)
    gesto.rilascia()
    expect(c.voci).toHaveLength(2)
    expect(inizioBattuta(corrente(c).griglia as Griglia, 2)).toBeCloseTo(4.75, 9)
    expect(corrente(annulla(c)).griglia).toBe(presa)
  })

  it('dopo un trascinamento non lo sceglie', () => {
    const { o, scegli } = opzioni({ griglia: conMarcatore })
    const gesto = gestoBattuta(o)
    gesto.muovi(4 * PXS + 10, false)
    gesto.rilascia()
    expect(scegli).not.toHaveBeenCalled()
  })
})

describe('un clic sulla linea di una battuta senza marcatore', () => {
  it('sceglie il tratto di quel punto, oltre a non scegliere nessun marcatore', () => {
    const { o, scegli, tratto } = opzioni({ griglia: g })
    gestoBattuta(o).rilascia()
    expect(scegli).toHaveBeenCalledWith(null)
    expect(tratto).toHaveBeenCalledWith(4)
  })

  it('sul rombo di un marcatore sceglie il marcatore, non il tratto', () => {
    const conMarcatore: Griglia = { ...g, marcatori: [...g.marcatori, { battuta: 2, bpm: 90, battiti: 4, graduale: false }] }
    const { o, tratto } = opzioni({ griglia: conMarcatore })
    gestoBattuta(o).rilascia()
    expect(tratto).not.toHaveBeenCalled()
  })

  it('dopo un trascinamento non sceglie il tratto', () => {
    const { o, tratto } = opzioni({ griglia: g })
    const gesto = gestoBattuta(o)
    gesto.muovi(4 * PXS + 10, false)
    gesto.rilascia()
    expect(tratto).not.toHaveBeenCalled()
  })
})

describe('il gesto su un punto vuoto della striscia delle battute', () => {
  const striscia = () => {
    const spostaGriglia = vi.fn()
    const trattoTra = vi.fn()
    const gesto = gestoStriscia({ xPartenza: 5 * PXS, tempoDa, spostaGriglia, trattoTra })
    return { gesto, spostaGriglia, trattoTra }
  }

  it('un clic seleziona il tratto tra i due rombi che stanno attorno al punto', () => {
    const { gesto, spostaGriglia, trattoTra } = striscia()
    gesto.rilascia()
    expect(trattoTra).toHaveBeenCalledWith(5)
    expect(spostaGriglia).not.toHaveBeenCalled()
  })

  it('con un tremolio sotto i 3 px resta un clic', () => {
    const { gesto, spostaGriglia, trattoTra } = striscia()
    gesto.muovi(5 * PXS + 2)
    gesto.rilascia()
    expect(trattoTra).toHaveBeenCalledWith(5)
    expect(spostaGriglia).not.toHaveBeenCalled()
  })

  it('da 3 px in poi sposta tutta la griglia e non seleziona nessun tratto', () => {
    const { gesto, spostaGriglia, trattoTra } = striscia()
    gesto.muovi(5 * PXS + 10)
    expect(spostaGriglia).toHaveBeenLastCalledWith(10 / PXS)
    gesto.rilascia()
    expect(trattoTra).not.toHaveBeenCalled()
  })
})

describe('la presa sulla linea, uguale per clic e doppio clic a ogni zoom', () => {
  const conMarcatore: Griglia = { ...g, marcatori: [...g.marcatori, { battuta: 2, bpm: 120, battiti: 4, graduale: false }] }

  it('un punto a d pixel dal rombo lo prende per il clic se e solo se lo prende per il doppio clic', () => {
    for (const pxs of [2, 5, 10, 20, 40, 80]) {
      // la battuta larga 2 s sta su 2·pxs pixel: la presa è al massimo un quarto
      const presa = Math.min(8, (2 * pxs) / 4)
      for (let d = 0; d <= 12; d += 0.5) {
        for (const lato of [-1, 1]) {
          const t = 4 + (lato * d) / pxs
          const prende = d <= presa
          expect(battutaPresa(conMarcatore, t, pxs) === 2, `clic a ${d} px, ${pxs} px/s`).toBe(prende)
          expect(marcatoreAl(conMarcatore, t, pxs) === 2, `doppio clic a ${d} px, ${pxs} px/s`).toBe(prende)
        }
      }
    }
  })

  it('il doppio clic prende solo i marcatori, il clic anche le altre linee', () => {
    expect(battutaPresa(conMarcatore, 6, 40)).toBe(3)
    expect(marcatoreAl(conMarcatore, 6, 40)).toBeUndefined()
  })
})

describe('spostare una battuta di zero', () => {
  it('lascia la stessa griglia, a cascata o da sola', () => {
    const con = { ...g, marcatori: [...g.marcatori, { battuta: 2, bpm: 90, battiti: 4, graduale: false }] }
    for (const griglia of [g, con]) {
      for (const n of [0, 1, 2, 3]) {
        for (const sola of [false, true]) {
          expect(spostaBattuta(griglia, n, inizioBattuta(griglia, n), sola)).toBe(griglia)
        }
      }
    }
  })
})

describe("il gesto su un punto vuoto dell'onda", () => {
  const onda = (extra: Partial<OpzioniGestoOnda> = {}) => {
    const cursore = vi.fn()
    const tratto = vi.fn()
    const estendi = vi.fn()
    const senzaTratto = vi.fn()
    const o: OpzioniGestoOnda = { estende: false, xPartenza: 10 * PXS, tempoDa, cursore, tratto, estendi, senzaTratto, ...extra }
    return { o, cursore, tratto, estendi, senzaTratto }
  }

  it('un clic mette il cursore e toglie il tratto', () => {
    const { o, cursore, senzaTratto, estendi } = onda()
    const gesto = gestoOnda(o)
    expect(cursore).toHaveBeenCalledWith(10, false)
    gesto.rilascia()
    expect(senzaTratto).toHaveBeenCalledTimes(1)
    expect(estendi).not.toHaveBeenCalled()
  })

  it('Maiuscolo+clic non muove il cursore: estende il tratto dal cursore al punto', () => {
    const { o, cursore, estendi, senzaTratto } = onda({ estende: true })
    const gesto = gestoOnda(o)
    gesto.muovi(10 * PXS + 2, true)
    gesto.rilascia()
    expect(cursore).not.toHaveBeenCalled()
    expect(estendi).toHaveBeenCalledWith(10)
    expect(senzaTratto).not.toHaveBeenCalled()
  })

  it('trascinando si seleziona il tratto, a destra o a sinistra del punto di partenza', () => {
    const { o, tratto, senzaTratto, estendi } = onda()
    const gesto = gestoOnda(o)
    gesto.muovi(10 * PXS + 2, false)
    expect(tratto).not.toHaveBeenCalled()
    gesto.muovi(14 * PXS, false)
    expect(tratto).toHaveBeenLastCalledWith({ da: 10, a: 14 }, false)
    gesto.muovi(7 * PXS, false)
    expect(tratto).toHaveBeenLastCalledWith({ da: 7, a: 10 }, false)
    gesto.rilascia()
    expect(senzaTratto).not.toHaveBeenCalled()
    expect(estendi).not.toHaveBeenCalled()
  })

  it("Maiuscolo durante il trascinamento sospende ancora l'aggancio alle battute", () => {
    const { o, tratto } = onda()
    const gesto = gestoOnda(o)
    gesto.muovi(14 * PXS, true)
    expect(tratto).toHaveBeenLastCalledWith({ da: 10, a: 14 }, true)
  })

  it("Maiuscolo+trascina mette il cursore libero all'inizio, come prima, e seleziona il tratto", () => {
    const { o, cursore, tratto, estendi } = onda({ estende: true })
    const gesto = gestoOnda(o)
    expect(cursore).not.toHaveBeenCalled()
    gesto.muovi(14 * PXS, true)
    gesto.muovi(15 * PXS, true)
    expect(cursore).toHaveBeenCalledTimes(1)
    expect(cursore).toHaveBeenCalledWith(10, true)
    expect(tratto).toHaveBeenLastCalledWith({ da: 10, a: 15 }, true)
    gesto.rilascia()
    expect(estendi).not.toHaveBeenCalled()
  })
})

describe('tastoSceglieMarcatore', () => {
  it('Invio e Spazio scelgono il rombo a fuoco, gli altri tasti no', () => {
    expect(tastoSceglieMarcatore('Enter')).toBe(true)
    expect(tastoSceglieMarcatore(' ')).toBe(true)
    for (const altro of ['Delete', 'Tab', 'a', 'Escape', 'ArrowLeft']) expect(tastoSceglieMarcatore(altro)).toBe(false)
  })
})

describe('eClicSinistro', () => {
  it('il tasto destro e il centrale non avviano gesti, su nessun sistema', () => {
    for (const sistema of ['mac', 'altro'] as const) {
      expect(eClicSinistro({ button: 2, ctrlKey: false }, sistema)).toBe(false)
      expect(eClicSinistro({ button: 1, ctrlKey: false }, sistema)).toBe(false)
      expect(eClicSinistro({ button: 0, ctrlKey: false }, sistema)).toBe(true)
    }
  })

  it('Ctrl+clic su Mac è il tasto destro; altrove resta un clic sinistro', () => {
    expect(eClicSinistro({ button: 0, ctrlKey: true }, 'mac')).toBe(false)
    expect(eClicSinistro({ button: 0, ctrlKey: true }, 'altro')).toBe(true)
  })
})

describe('seguiTrascinamento', () => {
  const evento = (tipo: string) => new Event(tipo)

  it.each(['pointerup', 'pointercancel', 'lostpointercapture'])('%s chiude il gesto, una volta sola', (fine) => {
    const el = new EventTarget()
    const sposta = vi.fn()
    const lascia = vi.fn()
    seguiTrascinamento(el, sposta, lascia)
    el.dispatchEvent(evento('pointermove'))
    expect(sposta).toHaveBeenCalledTimes(1)
    el.dispatchEvent(evento(fine))
    el.dispatchEvent(evento('pointerup'))
    el.dispatchEvent(evento('lostpointercapture'))
    expect(lascia).toHaveBeenCalledTimes(1)
    el.dispatchEvent(evento('pointermove'))
    expect(sposta).toHaveBeenCalledTimes(1)
  })
})
