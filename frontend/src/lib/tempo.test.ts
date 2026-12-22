import { describe, expect, it } from 'vitest'
import { aggancia, type Scheda } from './editor'
import { annulla, corrente, fai, inizia } from './cronologia'
import { aggiungiMarcatore, battutaIn, bpmDopoTratto, conRampa, cambiaMarcatore, daDueBattute, dimezza, fissa, lunghezzaBattuta, marcatoreDi, raddoppia, formatBattute, formatMinutiSecondi, inizioBattuta, segniRighello, spostaBattuta, spostaDiBattiti, stiraFinoA, spostaGriglia, togliMarcatore, tratti, unoQui, type Griglia, type Marcatore } from './tempo'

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

describe('stirare il tratto fino a un marcatore (rombo trascinato, come in Reaper)', () => {
  // confini non tondi: battute 0-3 in 3/4 a 97,3 BPM, 4-7 in 4/4 a 118,37, poi 4/4 a 90,5504
  const g: Griglia = { prima_battuta_s: 0.4731, marcatori: [m(0, 97.3, 3), m(4, 118.37), m(8, 90.5504)] }
  const durataTratto = (h: Griglia, da: number, a: number) => inizioBattuta(h, a) - inizioBattuta(h, da)
  const bpmDi = (h: Griglia, n: number) => h.marcatori.find((x) => x.battuta === n)!.bpm

  it('le battute in mezzo si stirano in modo uniforme e il rombo arriva dove si rilascia', () => {
    const t = inizioBattuta(g, 8) + 0.6173
    const h = stiraFinoA(g, 8, t)
    expect(inizioBattuta(h, 8)).toBeCloseTo(t, 9)
    const d = durataTratto(h, 4, 8) / 4
    for (const k of [4, 5, 6, 7]) expect(inizioBattuta(h, k + 1) - inizioBattuta(h, k)).toBeCloseTo(d, 9)
    // il marcatore prima cambia BPM (4 battute da 4 battiti in D secondi), il suo battiti resta
    expect(bpmDi(h, 4)).toBeCloseTo((60 * 16) / (t - inizioBattuta(g, 4)), 9)
    expect(h.marcatori.find((x) => x.battuta === 4)).toMatchObject({ battiti: 4, graduale: false })
    // il tratto prima del precedente non si muove
    for (const k of [0, 1, 2, 3, 4]) expect(inizioBattuta(h, k)).toBeCloseTo(inizioBattuta(g, k), 9)
  })

  it('le battute dopo tengono la durata di prima, al decimillesimo', () => {
    const h = stiraFinoA(g, 8, inizioBattuta(g, 8) - 0.9021)
    for (const k of [8, 9, 12, 30])
      expect(inizioBattuta(h, k + 1) - inizioBattuta(h, k)).toBeCloseTo(inizioBattuta(g, k + 1) - inizioBattuta(g, k), 4)
    expect(bpmDi(h, 8)).toBe(90.5504)
    expect(h.marcatori.map((x) => x.battuta)).toEqual([0, 4, 8])
  })

  it('con marcatori dopo, anche loro tengono la durata e si spostano insieme', () => {
    const con: Griglia = { ...g, marcatori: [...g.marcatori, m(12, 140.25, 3)] }
    const t = inizioBattuta(con, 8) + 0.31
    const h = stiraFinoA(con, 8, t)
    for (const k of [8, 11, 12, 15]) expect(inizioBattuta(h, k + 1) - inizioBattuta(h, k)).toBeCloseTo(inizioBattuta(con, k + 1) - inizioBattuta(con, k), 4)
    expect(inizioBattuta(h, 12) - inizioBattuta(h, 8)).toBeCloseTo(inizioBattuta(con, 12) - inizioBattuta(con, 8), 4)
    expect(inizioBattuta(h, 12)).toBeCloseTo(inizioBattuta(con, 12) + 0.31, 4)
  })

  it('con il precedente a 3 battiti il BPM tiene conto dei battiti', () => {
    const t = inizioBattuta(g, 4) + 1.9
    const h = stiraFinoA(g, 4, t)
    expect(bpmDi(h, 0)).toBeCloseTo((60 * 12) / (t - g.prima_battuta_s), 9)
    expect(h.marcatori[0].battiti).toBe(3)
    expect(inizioBattuta(h, 4)).toBeCloseTo(t, 9)
  })

  it('se il precedente è graduale conserva la rampa ricalcolando il BPM di partenza', () => {
    const rampa: Griglia = { prima_battuta_s: 0.4731, marcatori: [m(0, 97.3, 3), { ...m(4, 118.37), graduale: true }, m(8, 126.7)] }
    const t = inizioBattuta(rampa, 8) + 0.8317
    const h = stiraFinoA(rampa, 8, t)
    const d = t - inizioBattuta(rampa, 4)
    const da = bpmDi(h, 4)
    // durata = 120·battiti / (bpm_da + bpm_a), come ramp_offset_s
    expect(d).toBeCloseTo((120 * 16) / (da + 126.7), 9)
    expect(h.marcatori.find((x) => x.battuta === 4)!.graduale).toBe(true)
    expect(bpmDi(h, 8)).toBe(126.7)
    expect(inizioBattuta(h, 8)).toBeCloseTo(t, 6)
    // la rampa passa davvero dal rombo: le battute sono ordinate e finiscono a t
    expect(durataTratto(h, 4, 8)).toBeCloseTo(d, 6)
    expect(inizioBattuta(h, 9) - inizioBattuta(h, 8)).toBeCloseTo((60 * 4) / 126.7, 4)
  })

  it('si ferma al limite di 20 e 400 BPM', () => {
    const lento = stiraFinoA(g, 8, 1000)
    expect(bpmDi(lento, 4)).toBeCloseTo(20, 9)
    expect(inizioBattuta(lento, 8) - inizioBattuta(lento, 4)).toBeCloseTo((60 * 16) / 20, 9)
    const veloce = stiraFinoA(g, 8, inizioBattuta(g, 4) + 0.001)
    expect(bpmDi(veloce, 4)).toBeCloseTo(400, 9)
    const rampa: Griglia = { prima_battuta_s: 0, marcatori: [{ ...m(0, 100), graduale: true }, m(4, 120)] }
    const r = stiraFinoA(rampa, 4, 1000)
    expect(bpmDi(r, 0)).toBeCloseTo(20, 9)
    const r2 = stiraFinoA(rampa, 4, 0.001)
    expect(bpmDi(r2, 0)).toBeCloseTo(400, 9)
  })

  it('senza spostamento la griglia è la stessa; la battuta 0 sposta tutta la griglia', () => {
    expect(stiraFinoA(g, 8, inizioBattuta(g, 8))).toBe(g)
    expect(stiraFinoA(g, 0, 2.5)).toEqual(spostaBattuta(g, 0, 2.5, false))
  })

  it('su una linea senza marcatore ne crea uno con il tempo che c\'era e stira dal precedente', () => {
    const t = inizioBattuta(g, 6) + 0.4
    const h = stiraFinoA(g, 6, t)
    expect(h.marcatori.map((x) => x.battuta)).toEqual([0, 4, 6, 8])
    expect(inizioBattuta(h, 6)).toBeCloseTo(t, 9)
    expect(inizioBattuta(h, 7) - inizioBattuta(h, 6)).toBeCloseTo(inizioBattuta(g, 7) - inizioBattuta(g, 6), 4)
    expect(inizioBattuta(h, 8) - inizioBattuta(h, 6)).toBeCloseTo(inizioBattuta(g, 8) - inizioBattuta(g, 6), 4)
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

describe('rampa nel tratto (accelerando e rallentando)', () => {
  // 120 BPM in 4/4, battute di 2 s dalla 0 a 0,5 s
  const g = fissa(120, 0.5, 4)
  // dalla battuta 45 (90,5 s, qui «uno» a 90,5504 s) per 16 battute fino a 130,5504 s
  const a = 90.5504
  const b = 130.5504
  const durata = (h: Griglia, n: number) => inizioBattuta(h, n + 1) - inizioBattuta(h, n)
  const fatta = (esito: ReturnType<typeof conRampa>): Griglia => {
    if ('errore' in esito) throw new Error(esito.errore)
    return esito.griglia
  }

  it('la rampa parte sul primo «uno» e finisce esattamente sul secondo, anche con confini non tondi', () => {
    const h = fatta(conRampa(g, a, b, 16, 120))
    expect(Math.abs(inizioBattuta(h, 45) - a)).toBeLessThan(1e-4)
    expect(Math.abs(inizioBattuta(h, 61) - b)).toBeLessThan(1e-4)
  })

  it('il BPM di partenza viene dalla durata: 120·battiti/(da + a) dura quanto il tratto', () => {
    const h = fatta(conRampa(g, a, b, 16, 120))
    const marcatore = marcatoreDi(h, 45)
    expect(marcatore.graduale).toBe(true)
    expect(marcatore.battiti).toBe(4)
    // 16 battute da 4 battiti in 40 s: media 96 BPM, quindi si parte da 72 per arrivare a 120
    expect(marcatore.bpm).toBeCloseTo((120 * 16 * 4) / 40 - 120, 9)
    expect(marcatoreDi(h, 61)).toMatchObject({ battuta: 61, bpm: 120, graduale: false })
  })

  it("le battute della rampa si accorciano a ogni battuta, quelle dopo restano a 2 s", () => {
    const h = fatta(conRampa(g, a, b, 16, 120))
    const lunghe = Array.from({ length: 16 }, (_, j) => durata(h, 45 + j))
    expect(lunghe.every((d, j) => j === 0 || d < lunghe[j - 1])).toBe(true)
    for (let n = 61; n < 70; n++) expect(durata(h, n)).toBeCloseTo(2, 9)
  })

  it('le battute prima della 44 non si muovono', () => {
    const h = fatta(conRampa(g, a, b, 16, 120))
    for (const n of [0, 10, 44]) expect(inizioBattuta(h, n)).toBeCloseTo(inizioBattuta(g, n), 9)
  })

  it('anche un rallentando: si parte più veloci di dove si arriva', () => {
    const h = fatta(conRampa(g, a, b, 16, 60))
    expect(marcatoreDi(h, 45).bpm).toBeCloseTo(132, 9)
    expect(Math.abs(inizioBattuta(h, 61) - b)).toBeLessThan(1e-4)
  })

  it('i marcatori in mezzo spariscono; quelli dopo e il loro tempo restano, battute dopo comprese', () => {
    // 120 BPM dalla 0, 100 BPM dalla 10, 90 BPM in 3/4 dalla 30
    const molti: Griglia = { prima_battuta_s: 0.8123, marcatori: [m(0, 120), m(10, 100), m(30, 90, 3)] }
    const da = inizioBattuta(molti, 4) + 0.0031
    const fine = inizioBattuta(molti, 20)
    const h = fatta(conRampa(molti, da, fine + 0.0017, 16, bpmDopoTratto(molti, da, 16)))
    // il 3 è della battuta prima, accorciata o allungata di qualche millesimo come in spostaBattuta
    expect(h.marcatori.map((x) => x.battuta)).toEqual([0, 3, 4, 20, 30])
    expect(marcatoreDi(h, 20)).toMatchObject({ bpm: 100, battiti: 4, graduale: false })
    expect(marcatoreDi(h, 30)).toMatchObject({ bpm: 90, battiti: 3 })
    expect(Math.abs(inizioBattuta(h, 20) - (fine + 0.0017))).toBeLessThan(1e-4)
    for (const n of [20, 25, 29, 30, 40]) expect(durata(h, n)).toBeCloseTo(durata(molti, n), 9)
  })

  it('i battiti per battuta del tratto restano quelli del suo marcatore', () => {
    const valzer = fissa(120, 0, 3)
    const h = fatta(conRampa(valzer, 10.5003, 40.5003, 20, 100))
    // 20 battute da 3 battiti in 30 s: 120·60/30 = 240 BPM di somma, quindi si parte da 140
    expect(marcatoreDi(h, 7).bpm).toBeCloseTo(140, 9)
    expect(marcatoreDi(h, 7).battiti).toBe(3)
    expect(Math.abs(inizioBattuta(h, 27) - 40.5003)).toBeLessThan(1e-4)
  })

  it('dalla battuta 0 la griglia intera si sposta e la rampa finisce comunque sul secondo «uno»', () => {
    // la prima battuta si scrive al decimillesimo: 0,50004 diventa 0,5
    const h = fatta(conRampa(g, 0.50004, 8.50004, 4, 120))
    expect(Math.abs(inizioBattuta(h, 4) - 8.50004)).toBeLessThan(1e-4)
  })

  it('con un BPM di arrivo diverso, dopo il tratto si va a quello', () => {
    const h = fatta(conRampa(g, a, b, 16, 150))
    expect(marcatoreDi(h, 61).bpm).toBe(150)
    expect(durata(h, 70)).toBeCloseTo(240 / 150, 9)
    expect(Math.abs(inizioBattuta(h, 61) - b)).toBeLessThan(1e-4)
  })

  it('il BPM che c\'è dopo il tratto è quello della battuta dove finisce', () => {
    const molti: Griglia = { prima_battuta_s: 0.8123, marcatori: [m(0, 120), m(10, 100)] }
    expect(bpmDopoTratto(molti, inizioBattuta(molti, 4) + 0.01, 12)).toBeCloseTo(100, 9)
    expect(bpmDopoTratto(molti, inizioBattuta(molti, 4), 3)).toBeCloseTo(120, 9)
  })

  it('un BPM di partenza a zero o negativo non si applica: dice cosa cambiare', () => {
    // 4 battute in 8,05 s: la somma dei BPM è 238,5; arrivare a 400 vorrebbe partire sotto zero
    const esito = conRampa(g, 10, 18.05, 4, 400)
    expect(esito).toHaveProperty('errore')
    expect((esito as { errore: string }).errore).toMatch(/BPM di partenza/)
    expect((esito as { errore: string }).errore).toMatch(/238,5/)
  })

  it('un BPM di partenza assurdo non si applica', () => {
    // 4 battute in 3 s: la somma dei BPM è 640; arrivando a 60 si partirebbe da 580
    expect(conRampa(g, 10, 13, 4, 60)).toHaveProperty('errore')
  })

  it('tratto vuoto, zero battute o BPM di arrivo non valido: nessuna rampa', () => {
    expect(conRampa(g, 10, 10, 4, 120)).toHaveProperty('errore')
    expect(conRampa(g, 10, 18, 0, 120)).toHaveProperty('errore')
    expect(conRampa(g, 10, 18, 2.5, 120)).toHaveProperty('errore')
    expect(conRampa(g, 10, 18, 4, 0)).toHaveProperty('errore')
    expect(conRampa(g, 10, 18, 4, Number.NaN)).toHaveProperty('errore')
  })

  it('la cronologia la annulla con una voce sola', () => {
    const scheda = { griglia: g } as unknown as Scheda
    let c = inizia(scheda)
    c = fai(c, { ...corrente(c), griglia: fatta(conRampa(g, a, b, 16, 120)) }, 'Rampa di 16 battute a 120 BPM', null)
    expect(corrente(c).griglia).not.toBe(g)
    expect(corrente(annulla(c)).griglia).toBe(g)
  })
})
