import { describe, expect, it } from 'vitest'
import { aggancia } from './editor'
import { aggiungiMarcatore, battutaIn, cambiaMarcatore, daDueBattute, dimezza, fissa, lunghezzaBattuta, marcatoreDi, raddoppia, formatBattute, formatMinutiSecondi, inizioBattuta, segniRighello, spostaBattuta, spostaDiBattiti, spostaGriglia, togliMarcatore, tratti, unoQui, type Griglia, type Marcatore } from './tempo'

import casi from './casi-griglia.json'

const m = (battuta: number, bpm: number, battiti = 4): Marcatore => ({ battuta, bpm, battiti, graduale: false })

describe('formatMinutiSecondi', () => {
  it('scrive minuti e secondi con due cifre per i secondi', () => {
    expect(formatMinutiSecondi(0)).toBe('0:00')
    expect(formatMinutiSecondi(65.9)).toBe('1:05')
    expect(formatMinutiSecondi(252.578)).toBe('4:12')
  })

  it('tratta i valori negativi o non numerici come zero', () => {
    expect(formatMinutiSecondi(-3)).toBe('0:00')
    expect(formatMinutiSecondi(Number.NaN)).toBe('0:00')
  })
})

describe('formatBattute', () => {
  const kang = fissa(108, 2.095, 4)

  it('scrive battuta e battito, con le battute contate da 0 come nelle schede', () => {
    expect(formatBattute(17.651, kang)).toBe('7.1')
    expect(formatBattute(17.651 + 3 * (60 / 108) + 0.01, kang)).toBe('7.4')
  })

  it('un inizio arrotondato al millesimo resta sulla sua battuta', () => {
    expect(formatBattute(53.206, kang)).toBe('23.1')
    expect(formatBattute(88.762, kang)).toBe('39.1')
  })

  it('prima della prima battuta usa battute negative', () => {
    expect(formatBattute(1.0, kang)).toBe('-1.3')
  })

  it('senza griglia ripiega sui minuti', () => {
    expect(formatBattute(65.9, null)).toBe('1:05')
  })
})

describe('segniRighello', () => {
  // 120 BPM in 4/4: battuta di 2 s, battito di 0,5 s; il primo uno a 1 s
  const g = fissa(120, 1, 4)

  it('segna ogni battuta con il suo numero, contato come nelle schede, e ogni battito', () => {
    const segni = segniRighello(g, 6, 40)
    expect(segni.filter((s) => s.tipo === 'battuta').map((s) => [s.t, s.numero])).toEqual([
      [1, 0],
      [3, 1],
      [5, 2],
    ])
    expect(segni.filter((s) => s.tipo === 'battito').map((s) => s.t)).toEqual([0, 0.5, 1.5, 2, 2.5, 3.5, 4, 4.5, 5.5])
  })

  it('senza spazio toglie i battiti e numera una battuta ogni 2, 4, 8…', () => {
    // 4 px al secondo: battuta di 8 px, battito di 2 px
    const segni = segniRighello(g, 40, 4)
    expect(segni.some((s) => s.tipo === 'battito')).toBe(false)
    const numerate = segni.filter((s) => s.numero !== null).map((s) => s.numero)
    expect(numerate.slice(0, 3)).toEqual([0, 4, 8])
  })
})

describe('spostare la griglia intera', () => {
  // 120 BPM in 4/4: battito 0,5 s, battuta 2 s
  const g = fissa(120, 1, 4)

  it('di battiti: il brano in levare di due movimenti è due clic su +1', () => {
    expect(spostaDiBattiti(spostaDiBattiti(g, 1), 1).prima_battuta_s).toBe(2)
    expect(spostaDiBattiti(g, -1).prima_battuta_s).toBe(0.5)
    expect(spostaDiBattiti(g, 4).prima_battuta_s).toBe(3)
  })

  it('una prima battuta che andrebbe prima di 0 prende la battuta dopo: la griglia è la stessa', () => {
    expect(spostaDiBattiti(g, -3).prima_battuta_s).toBe(1.5)
    expect(spostaGriglia(g, -1.2).prima_battuta_s).toBeCloseTo(1.8, 9)
  })

  it('di secondi, arrotondando al decimillesimo', () => {
    expect(spostaGriglia(g, 0.123456).prima_battuta_s).toBe(1.1235)
  })

  it("l'uno è qui: il battito più vicino alla testina diventa il primo della battuta", () => {
    // testina a 2,45 s: il battito più vicino è 2,5 (il 4° della battuta da 1); ora gli «uno»
    // cadono a 0,5, 2,5, 4,5… e la prima battuta resta la più vicina a quella di prima (1)
    const nuova = unoQui(g, 2.45)
    expect(nuova.prima_battuta_s).toBe(0.5)
    expect(formatBattute(2.5, nuova)).toMatch(/\.1$/)
    // la prima battuta resta la più vicina a quella di prima: la numerazione non salta
    expect(unoQui(fissa(120, 9, 4), 30.6).prima_battuta_s).toBe(8.5)
  })

  it('il resto della griglia non cambia', () => {
    expect(unoQui(g, 7.7).marcatori).toEqual(g.marcatori)
  })
})

describe('mappa del tempo a marcatori (come domain/grid.py)', () => {
  // 120 BPM in 4/4 dalla battuta 0 a 1 s; la battuta 9 dura 2,5 s (96 BPM), dalla 10 di nuovo 120
  const g: Griglia = { prima_battuta_s: 1, marcatori: [m(0, 120), m(9, 96), m(10, 120)] }

  it('inizio delle battute: ogni marcatore vale fino al prossimo', () => {
    expect([5, 9, 10, 11, -1].map((n) => inizioBattuta(g, n))).toEqual([11, 19, 21.5, 23.5, -1])
  })

  it('i tratti portano i battiti del loro marcatore', () => {
    const h: Griglia = { prima_battuta_s: 1, marcatori: [m(0, 120), m(8, 90, 3)] }
    expect(tratti(h)).toEqual([
      { da: 0, inizio: 1, durata: 2, fine: 8, battiti: 4 },
      { da: 8, inizio: 17, durata: 2, fine: null, battiti: 3 },
    ])
    expect(formatBattute(17 + 2 * (2 / 3) + 0.01, h)).toBe('8.3')
  })

  it('battuta in cui cade un istante, con la tolleranza al millesimo', () => {
    expect([21.4, 21.497, 21.5, 0.5].map((t) => battutaIn(g, t))).toEqual([9, 10, 10, -1])
  })

  it('lunghezza della battuta in cui cade un istante', () => {
    expect([20, 21.5, 0.5].map((t) => lunghezzaBattuta(g, t))).toEqual([2.5, 2, 2])
  })

  it('formato in battute e aggancio seguono i marcatori', () => {
    expect(formatBattute(21.5, g)).toBe('10.1')
    expect(formatBattute(20.25, g)).toBe('9.3') // battuta 9 lunga 2,5 s: battito di 0,625 s
    expect(aggancia(21.2, g, true)).toBe(21.5)
    expect(aggancia(20, g, true)).toBe(19)
  })

  it('il righello mette le battute dove dicono i marcatori, con i battiti di ognuno', () => {
    const battute = segniRighello(g, 26, 100).filter((s) => s.tipo === 'battuta').map((s) => s.t)
    expect(battute).toEqual([1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21.5, 23.5, 25.5])
    const valzer: Griglia = { prima_battuta_s: 0, marcatori: [m(0, 120), m(1, 90, 3)] }
    expect(segniRighello(valzer, 4, 100).filter((s) => s.tipo === 'battito').map((s) => s.t)).toEqual([
      0.5, 1, 1.5, 2 + 2 / 3, 2 + 4 / 3,
    ])
  })

  it('spostare la griglia intera sposta anche i marcatori', () => {
    const s = spostaDiBattiti(g, 1)
    expect(s.prima_battuta_s).toBe(1.5)
    expect([9, 10].map((n) => inizioBattuta(s, n))).toEqual([19.5, 22])
  })

  it('una prima battuta che andrebbe prima di 0 prende la battuta dopo: i marcatori si spostano con le loro battute', () => {
    const s = spostaGriglia(g, -1.5)
    expect(s.prima_battuta_s).toBe(1.5)
    expect(s.marcatori.map((x) => x.battuta)).toEqual([0, 8, 9])
    expect([8, 9].map((n) => inizioBattuta(s, n))).toEqual([17.5, 20])
  })
})

describe('battute prima della prima', () => {
  it('continuano il primo tratto all’indietro, come nel motore', () => {
    const h: Griglia = { prima_battuta_s: 5, marcatori: [m(0, 240 / 2.25)] }
    expect(inizioBattuta(h, -1)).toBeCloseTo(2.75, 9)
    expect([3.5, 0.5].map((t) => battutaIn(h, t))).toEqual([-1, -2])
  })
})

describe('spostare una battuta', () => {
  // 120 BPM, battute di 2 s dalla 0 a 1 s
  const g = fissa(120, 1, 4)
  const inizi = (h: Griglia, n: number[]) => n.map((k) => +inizioBattuta(h, k).toFixed(9))

  it('a cascata: la battuta e tutte le successive, le precedenti ferme', () => {
    const h = spostaBattuta(g, 10, 21.5, false)
    expect(inizi(h, [5, 9, 10, 11, 30])).toEqual([11, 19, 21.5, 23.5, 61.5])
    expect(h.marcatori.map((x) => x.battuta)).toEqual([0, 9, 10])
  })

  it('con Alt solo quella: la precedente si allunga, la successiva si accorcia', () => {
    const h = spostaBattuta(g, 10, 21.5, true)
    expect(inizi(h, [9, 10, 11, 12, 30])).toEqual([19, 21.5, 23, 25, 61])
  })

  it('a cascata dopo altri marcatori: anche quelli dopo si spostano', () => {
    const prima = spostaBattuta(g, 20, 41.5, true)
    const h = spostaBattuta(prima, 10, 22, false)
    expect(inizi(h, [9, 10, 20, 21])).toEqual([19, 22, 42.5, 44])
  })

  it('tiene i battiti del tratto in cui cade', () => {
    const valzer: Griglia = { prima_battuta_s: 0, marcatori: [m(0, 120), m(4, 90, 3)] }
    const h = spostaBattuta(valzer, 6, 12.5, false)
    expect(h.marcatori.map((x) => [x.battuta, x.battiti])).toEqual([[0, 4], [4, 3], [5, 3], [6, 3]])
    expect(inizi(h, [5, 6, 7])).toEqual([10, 12.5, 14.5])
  })

  it('la battuta 0 a cascata sposta tutta la griglia; da sola tiene ferma la 1', () => {
    expect(spostaBattuta(g, 0, 1.5, false).prima_battuta_s).toBe(1.5)
    expect(spostaBattuta(g, 0, 1.5, false).marcatori).toEqual(g.marcatori)
    const sola = spostaBattuta(g, 0, 1.5, true)
    expect(inizi(sola, [0, 1, 2])).toEqual([1.5, 3, 5])
  })

  it('non scavalca le battute ferme vicine', () => {
    const h = spostaBattuta(g, 10, 15, false)
    expect(inizioBattuta(h, 10)).toBeGreaterThan(inizioBattuta(h, 9))
    const k = spostaBattuta(g, 10, 30, true)
    expect(inizioBattuta(k, 10)).toBeLessThan(inizioBattuta(k, 11))
  })

  it('togliere un marcatore fa continuare il tempo di quello prima, come in Reaper', () => {
    const h = togliMarcatore(spostaBattuta(g, 10, 21.5, true), 10)
    expect(h.marcatori.map((x) => x.battuta)).toEqual([0, 9, 11])
    expect(inizi(h, [9, 10, 11])).toEqual([19, 21.5, 24])
  })

  it('il marcatore della battuta 0 non si toglie', () => {
    expect(togliMarcatore(g, 0)).toEqual(g)
  })
})

describe('casi comuni con domain/grid.py (casi-griglia.json)', () => {
  for (const caso of casi.casi) {
    it(caso.nome, () => {
      const g = caso.griglia as Griglia
      for (const [n, s] of caso.battute) {
        expect(inizioBattuta(g, n)).toBeCloseTo(s, 7)
        // un istante appena dopo l'inizio cade nella sua battuta
        expect(battutaIn(g, s + 0.01)).toBe(n)
      }
    })
  }
})

describe('rampa (graduale, come Reaper)', () => {
  const rampa: Griglia = { prima_battuta_s: 0.5, marcatori: [{ ...m(0, 120), graduale: true }, m(8, 132)] }

  it('ogni battuta della rampa è un tratto, con i battiti uguali al suo interno', () => {
    const t = tratti(rampa)
    expect(t.map((x) => x.da)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8])
    expect(t.slice(0, 8).every((x, i) => x.fine === i + 1 && x.battiti === 4)).toBe(true)
    // le battute si accorciano: il tempo sale
    expect(t[1].durata).toBeLessThan(t[0].durata)
    expect(t[8]).toMatchObject({ fine: null, durata: 240 / 132 })
  })

  it('il formato in battute segue i battiti della battuta che si accorcia', () => {
    const inizio = inizioBattuta(rampa, 7)
    const battito = (inizioBattuta(rampa, 8) - inizio) / 4
    expect(formatBattute(inizio + 2 * battito + 0.01, rampa)).toBe('7.3')
  })

  it("un marcatore graduale senza un marcatore dopo resta fisso", () => {
    expect(tratti({ prima_battuta_s: 0, marcatori: [{ ...m(0, 120), graduale: true }] })).toEqual(tratti(fissa(120, 0, 4)))
  })
})

describe('marcatori nell\'editor', () => {
  // 120 BPM in 4/4 dalla battuta 0 a 1 s, battute di 2 s; dalla 8 a 90 BPM in 3/4 (battute di 2 s)
  const g: Griglia = { prima_battuta_s: 1, marcatori: [m(0, 120), m(8, 90, 3)] }
  const inizi = (h: Griglia, n: number[]) => n.map((k) => +inizioBattuta(h, k).toFixed(9))

  it('il marcatore in vigore su una battuta', () => {
    expect(marcatoreDi(g, 3)).toEqual(m(0, 120))
    expect(marcatoreDi(g, 8)).toEqual(m(8, 90, 3))
    expect(marcatoreDi(g, 20)).toEqual(m(8, 90, 3))
  })

  it('aggiungere un marcatore non sposta nessuna battuta', () => {
    const h = aggiungiMarcatore(g, 4)
    expect(h.marcatori.map((x) => x.battuta)).toEqual([0, 4, 8])
    expect(inizi(h, [3, 4, 9, 12])).toEqual(inizi(g, [3, 4, 9, 12]))
    // dove c'è già un marcatore non cambia niente
    expect(aggiungiMarcatore(g, 8)).toEqual(g)
  })

  it('aggiungere in una rampa la spezza in due rampe che passano per la stessa battuta', () => {
    const rampa: Griglia = { prima_battuta_s: 0, marcatori: [{ ...m(0, 120), graduale: true }, m(8, 132)] }
    const h = aggiungiMarcatore(rampa, 4)
    expect(h.marcatori.map((x) => [x.battuta, x.graduale])).toEqual([[0, true], [4, true], [8, false]])
    expect(inizioBattuta(h, 4)).toBeCloseTo(inizioBattuta(rampa, 4), 6)
    expect(inizioBattuta(h, 8)).toBeCloseTo(inizioBattuta(rampa, 8), 6)
  })

  it('cambiare BPM, battiti o graduale di un marcatore', () => {
    const h = cambiaMarcatore(g, 8, { bpm: 120 })
    expect(inizi(h, [8, 9])).toEqual([17, 18.5])
    expect(cambiaMarcatore(g, 8, { battiti: 4 }).marcatori[1]).toEqual(m(8, 90, 4))
    expect(cambiaMarcatore(g, 0, { graduale: true }).marcatori[0].graduale).toBe(true)
  })

  it('×2 raddoppia il tempo con gli stessi battiti: le battute si dimezzano, la musica resta dov\'è', () => {
    const h = raddoppia(g)
    expect(h.marcatori).toEqual([m(0, 240), m(16, 180, 3)])
    expect(inizi(h, [0, 2, 16, 18])).toEqual(inizi(g, [0, 1, 8, 9]))
  })

  it('÷2 dimezza il tempo: le battute raddoppiano, un marcatore su una battuta dispari va su quella prima', () => {
    expect(dimezza(raddoppia(g))).toEqual(g)
    const h = dimezza({ prima_battuta_s: 1, marcatori: [m(0, 120), m(5, 100)] })
    expect(h.marcatori).toEqual([m(0, 60), m(2, 50)])
  })

  it('BPM da due battute: la prima resta, l\'altra cade dopo le battute dette, le battute dopo non si muovono', () => {
    // fisso a 120 dalla battuta 0 a 1 s; la musica dice: battuta a 5 s, e 4 battute dopo a 13,4 s
    const h = daDueBattute(fissa(120, 1, 4), 5.02, 13.4, 4)
    expect(inizioBattuta(h, 2)).toBeCloseTo(5.02, 9)
    expect(inizioBattuta(h, 6)).toBeCloseTo(13.4, 9)
    expect(marcatoreDi(h, 3).bpm).toBeCloseTo((4 * 60 * 4) / (13.4 - 5.02), 9)
    // dopo, le battute hanno la durata di prima (2 s)
    expect(inizioBattuta(h, 7) - inizioBattuta(h, 6)).toBeCloseTo(2, 9)
    // i marcatori che stavano in mezzo spariscono
    const conMezzo = daDueBattute({ prima_battuta_s: 1, marcatori: [m(0, 120), m(4, 100)] }, 5.02, 13.4, 4)
    expect(conMezzo.marcatori.filter((x) => x.battuta > 2 && x.battuta < 6)).toEqual([])
  })
})
