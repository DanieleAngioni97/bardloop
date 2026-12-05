import { describe, expect, it } from 'vitest'
import {
  altezzaOnda,
  intervalloTessere,
  livelloDopoPassi,
  LARGHEZZA_TESSERA,
  LIVELLI_ZOOM,
  passiDaRotella,
  pixelAlSecondoVista,
  pixelRealiTessera,
  PIXEL_MASSIMI,
  scorrimentoDopoZoom,
  scorrimentoPerSeguire,
  segniDellaTessera,
  servonoPicchiFini,
  tessera,
  xNellaTessera,
  zoomPossibili,
} from './vista'

describe('scorrimentoPerSeguire', () => {
  it('non muove la vista se la testina è già visibile', () => {
    expect(scorrimentoPerSeguire(500, 0, 1000)).toBeNull()
  })

  it('quando la testina esce a destra, gira pagina e la porta vicino al bordo sinistro', () => {
    expect(scorrimentoPerSeguire(1200, 0, 1000)).toBe(1100)
  })

  it('quando la testina è a sinistra della vista (per esempio dopo un salto indietro), ci va', () => {
    expect(scorrimentoPerSeguire(300, 2000, 1000)).toBe(200)
  })

  it('non scorre prima dell\'inizio', () => {
    expect(scorrimentoPerSeguire(50, 900, 1000)).toBe(0)
  })
})

describe('zoomPossibili', () => {
  it('arriva a 2000 px/s anche su un brano di 5 o 10 minuti', () => {
    expect(Math.max(...zoomPossibili(300, LIVELLI_ZOOM))).toBe(2000)
    expect(Math.max(...zoomPossibili(600, LIVELLI_ZOOM))).toBe(2000)
  })

  it('parte dallo zoom più piccolo e cresce', () => {
    const livelli = zoomPossibili(300, LIVELLI_ZOOM)
    expect(livelli[0]).toBe(2)
    expect([...livelli].sort((a, b) => a - b)).toEqual(livelli)
  })

  it('toglie gli zoom che farebbero una vista troppo larga per il browser, ma lascia sempre il più piccolo', () => {
    expect(zoomPossibili(100_000, [2, 5, 2000])).toEqual([2, 5])
    expect(zoomPossibili(100_000_000, [2, 5])).toEqual([2])
  })
})

describe('tessere dell\'onda', () => {
  const durate = [300, 600]
  const dpr = [1, 2, 3]

  it('nessuna tessera supera il limite del canvas, a nessuno zoom, a nessuna durata, con dpr fino a 3', () => {
    for (const durata of durate) {
      for (const zoom of LIVELLI_ZOOM) {
        const totale = Math.round(durata * zoom)
        const ultima = Math.ceil(totale / LARGHEZZA_TESSERA) - 1
        for (const d of dpr) {
          for (const i of [0, 1, Math.floor(ultima / 2), ultima]) {
            expect(pixelRealiTessera(tessera(i, totale), d)).toBeLessThanOrEqual(PIXEL_MASSIMI)
          }
        }
      }
    }
  })

  it('anche con un dpr enorme (zoom del browser sopra uno schermo Retina) il canvas resta sotto il limite', () => {
    expect(pixelRealiTessera(tessera(0, 600 * 2000), 40)).toBeLessThanOrEqual(PIXEL_MASSIMI)
  })

  it('le tessere si susseguono senza buchi né sovrapposizioni e coprono tutta la larghezza', () => {
    const totale = 600 * 2000
    const ultima = Math.ceil(totale / LARGHEZZA_TESSERA) - 1
    let atteso = 0
    for (let i = 0; i <= ultima; i++) {
      const t = tessera(i, totale)
      expect(t.x).toBe(atteso)
      atteso += t.larghezza
    }
    expect(atteso).toBe(totale)
  })

  it('di una vista ne servono poche, e coprono la vista visibile', () => {
    const totale = 600 * 2000
    for (const scorrimento of [0, 5000, 123_457, totale - 1500]) {
      const { da, a } = intervalloTessere(totale, scorrimento, 1500, 1500)
      expect(a - da + 1).toBeLessThanOrEqual(5)
      expect(tessera(da, totale).x).toBeLessThanOrEqual(scorrimento)
      const ultima = tessera(a, totale)
      expect(ultima.x + ultima.larghezza).toBeGreaterThanOrEqual(Math.min(totale, scorrimento + 1500))
    }
  })

  it('a inizio e fine onda l\'intervallo non esce dalle tessere che esistono', () => {
    const totale = 5000
    expect(intervalloTessere(totale, 0, 1000, 1000).da).toBe(0)
    expect(intervalloTessere(totale, 4000, 1000, 1000).a).toBe(Math.ceil(totale / LARGHEZZA_TESSERA) - 1)
  })

  it('un istante cade nella tessera alla stessa x a cui cade fuori: righe e testina restano allineate', () => {
    const totale = Math.round(300 * 640)
    for (const t of [0, 3.2, 101.37, 299.99]) {
      const x = t * 640
      const t2 = tessera(Math.floor(x / LARGHEZZA_TESSERA), totale)
      expect(t2.x + xNellaTessera(x, t2)).toBeCloseTo(x, 9)
      expect(xNellaTessera(x, t2)).toBeGreaterThanOrEqual(0)
      expect(xNellaTessera(x, t2)).toBeLessThan(t2.larghezza)
    }
  })
})

describe('zoom attorno a un punto', () => {
  it('tiene fermo sotto il puntatore l\'istante che c\'era prima', () => {
    // il puntatore sta a 300 px dal bordo, sull'istante 50 s; da 40 a 640 px/s
    expect(scorrimentoDopoZoom(50, 300, 640)).toBe(50 * 640 - 300)
  })

  it('non scorre prima dell\'inizio', () => {
    expect(scorrimentoDopoZoom(0.5, 300, 40)).toBe(0)
  })
})

describe('passiDaRotella', () => {
  it('rotella verso l\'alto avvicina, verso il basso allontana', () => {
    expect(passiDaRotella(0, -100).passi).toBeGreaterThan(0)
    expect(passiDaRotella(0, 100).passi).toBeLessThan(0)
  })

  it('i piccoli scatti del pinch si sommano finché fanno un passo', () => {
    let resto = 0
    let passi = 0
    for (let i = 0; i < 20; i++) {
      const r = passiDaRotella(resto, -5)
      resto = r.resto
      passi += r.passi
    }
    expect(passi).toBe(2)
  })
})

describe('servonoPicchiFini', () => {
  it('i picchi a 100 al secondo bastano fino a 100 px/s, poi servono quelli a 1000', () => {
    expect(servonoPicchiFini(80)).toBe(false)
    expect(servonoPicchiFini(100)).toBe(false)
    expect(servonoPicchiFini(160)).toBe(true)
  })
})

describe('altezzaOnda', () => {
  it('senza valore salvato parte più bassa di prima (120 px)', () => {
    expect(altezzaOnda(null)).toBe(120)
  })

  it('usa il valore salvato, arrotondato', () => {
    expect(altezzaOnda('200.4')).toBe(200)
  })

  it('resta tra 60 e 400 px, anche con valori rovinati', () => {
    expect(altezzaOnda('10')).toBe(60)
    expect(altezzaOnda('9999')).toBe(400)
    expect(altezzaOnda('abc')).toBe(120)
  })
})

describe('segniDellaTessera', () => {
  // a 10 px al secondo la tessera 1 va da 2048 a 4096 px, cioè da 204,8 a 409,6 s
  const segni = [100, 196, 197, 204.8, 210, 300, 409.5, 409.6, 500].map((t) => ({ t, tipo: 'battuta' as const, numero: null }))
  const t1 = tessera(1, 5000)

  it('tiene i segni nella tessera e quelli fino a 80 px prima, che col numero sporgono dentro', () => {
    expect(segniDellaTessera(segni, 10, t1).map((s) => s.t)).toEqual([197, 204.8, 210, 300, 409.5])
  })

  it('la x si arrotonda al pixel come nel disegno: 4095,6 px è già fuori', () => {
    const elenco = [{ t: 409.54 }, { t: 409.56 }]
    expect(segniDellaTessera(elenco, 10, t1).map((s) => s.t)).toEqual([409.54])
  })

  it('senza segni non c’è niente', () => {
    expect(segniDellaTessera([], 10, t1)).toEqual([])
  })
})

describe('pixelAlSecondoVista', () => {
  it('su un brano normale è il livello scelto', () => {
    expect(pixelAlSecondoVista(180, 4)).toBe(LIVELLI_ZOOM[4])
    expect(pixelAlSecondoVista(180, 10)).toBe(2000)
  })

  it('su un brano lunghissimo il livello si ferma al più alto che la vista regge', () => {
    // 200000 s * 80 px/s = 16 milioni di pixel: oltre non si va
    expect(pixelAlSecondoVista(200000, 10)).toBe(80)
    expect(servonoPicchiFini(pixelAlSecondoVista(200000, 10))).toBe(false)
  })

  it('un livello oltre l’ultimo vale l’ultimo', () => {
    expect(pixelAlSecondoVista(180, 99)).toBe(2000)
  })
})

describe('livelloDopoPassi', () => {
  it('somma i passi e resta tra il primo livello e l’ultimo', () => {
    expect(livelloDopoPassi(3, 2, 11)).toBe(5)
    expect(livelloDopoPassi(3, -1, 11)).toBe(2)
    expect(livelloDopoPassi(1, -5, 11)).toBe(0)
    expect(livelloDopoPassi(9, 5, 11)).toBe(10)
  })

  it('passi che arrivano prima del render si sommano, applicati uno dopo l’altro', () => {
    let livello = 4
    for (const passi of [1, 1, 1]) livello = livelloDopoPassi(livello, passi, 11)
    expect(livello).toBe(7)
  })

  it('un livello rimasto oltre l’ultimo (brano più lungo di prima) conta come l’ultimo', () => {
    expect(livelloDopoPassi(10, -1, 8)).toBe(6)
    expect(livelloDopoPassi(10, 1, 8)).toBe(7)
  })
})
