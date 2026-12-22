import { describe, expect, it } from 'vitest'
import {
  inizioSwipe,
  rifiutaGesto,
  passoSwipe,
  puoScorrere,
  type EventoRotella,
  type NodoScorrimento,
  type StatoSwipe,
} from './swipe'

/** Applica una sequenza di eventi e restituisce le azioni scattate. */
function esegui(eventi: EventoRotella[], da: StatoSwipe = inizioSwipe()) {
  let stato = da
  const azioni: string[] = []
  for (const e of eventi) {
    const esito = passoSwipe(stato, e)
    stato = esito.stato
    if (esito.azione) azioni.push(esito.azione)
  }
  return { stato, azioni }
}

/** Un gesto: eventi ogni 16 ms, `dx` per evento. */
const gesto = (dx: number, quanti: number, t0 = 0, dy = 0): EventoRotella[] =>
  Array.from({ length: quanti }, (_, i) => ({ dx, dy, t: t0 + i * 16 }))

describe('passoSwipe', () => {
  it('uno swipe verso destra (rotella negativa) torna indietro, una volta sola', () => {
    expect(esegui(gesto(-20, 30)).azioni).toEqual(['indietro'])
  })

  it('uno swipe verso sinistra (rotella positiva) va avanti', () => {
    expect(esegui(gesto(20, 30)).azioni).toEqual(['avanti'])
  })

  it('un piccolo scorrimento non basta', () => {
    expect(esegui(gesto(-5, 5)).azioni).toEqual([])
  })

  it('lo scorrimento verticale non fa nulla, anche con un po di deriva orizzontale', () => {
    expect(esegui(gesto(-8, 40, 0, 30)).azioni).toEqual([])
  })

  it('un gesto diagonale più verticale che orizzontale non scatta', () => {
    expect(esegui(gesto(-20, 30, 0, 18)).azioni).toEqual([])
  })

  it('l inerzia dopo lo scatto non ne produce un secondo', () => {
    const { azioni } = esegui([...gesto(-20, 10), ...gesto(-40, 60, 160)])
    expect(azioni).toEqual(['indietro'])
  })

  it('una pausa di 300 ms chiude il gesto: il successivo può scattare', () => {
    const primo = gesto(-20, 10)
    const secondo = gesto(-20, 10, primo[primo.length - 1].t + 400)
    expect(esegui([...primo, ...secondo]).azioni).toEqual(['indietro', 'indietro'])
  })

  it('senza pausa, un nuovo gesto resta bloccato', () => {
    const primo = gesto(-20, 10)
    const secondo = gesto(-20, 10, primo[primo.length - 1].t + 100)
    expect(esegui([...primo, ...secondo]).azioni).toEqual(['indietro'])
  })

  it('un gesto troppo lento si disperde: non si accumula oltre la pausa', () => {
    const eventi = [0, 400, 800, 1200, 1600, 2000, 2400].map((t) => ({ dx: -30, dy: 0, t }))
    expect(esegui(eventi).azioni).toEqual([])
  })

  it('un cambio di direzione riparte da zero', () => {
    const { azioni } = esegui([...gesto(-20, 4), ...gesto(20, 4, 100)])
    expect(azioni).toEqual([])
  })
})

describe('rifiutaGesto', () => {
  it('un gesto iniziato su un elemento che scorre non scatta quando lo scorrimento arriva a fine corsa', () => {
    const rifiutato = rifiutaGesto(0)
    expect(esegui(gesto(-40, 20, 16), rifiutato).azioni).toEqual([])
  })

  it('dopo una pausa di 300 ms il gesto successivo torna libero', () => {
    const rifiutato = rifiutaGesto(0)
    expect(esegui(gesto(-40, 5, 500), rifiutato).azioni).toEqual(['indietro'])
  })

  it('dopo una conferma lunga, l\'inerzia arrivata a ritroso non conta come gesto nuovo', () => {
    // lo scatto è a 160 ms; la finestra di conferma resta aperta fino a 3000 ms e poi si riparte da lì
    const dopoLaConferma = rifiutaGesto(3000)
    const inerzia = [
      { dx: -30, dy: 0, t: 500 }, // evento rimasto in coda con l'ora in cui è nato, prima della chiusura
      { dx: -30, dy: 0, t: 2900 },
      ...gesto(-30, 20, 3016),
    ]
    expect(esegui(inerzia, dopoLaConferma).azioni).toEqual([])
  })

  it('un evento in ritardo non fa tornare indietro l\'orologio del gesto', () => {
    const { stato } = esegui([{ dx: -10, dy: 0, t: 1000 }, { dx: -10, dy: 0, t: 400 }])
    expect(stato.ultimo).toBe(1000)
  })
})

const nodo = (extra: Partial<NodoScorrimento> = {}): NodoScorrimento => ({
  overflowX: 'visible',
  scrollLeft: 0,
  scrollWidth: 100,
  clientWidth: 100,
  marcato: false,
  ...extra,
})

describe('puoScorrere', () => {
  it('senza elementi che scorrono o marcati, no', () => {
    expect(puoScorrere([nodo(), nodo()], -10)).toBe(false)
  })

  it('un elemento marcato blocca il gesto', () => {
    expect(puoScorrere([nodo(), nodo({ marcato: true })], 10)).toBe(true)
  })

  it('un antenato con overflow-x che può ancora scorrere in quella direzione blocca', () => {
    const lista = nodo({ overflowX: 'auto', scrollWidth: 400, scrollLeft: 100 })
    expect(puoScorrere([nodo(), lista], 10)).toBe(true)
    expect(puoScorrere([nodo(), lista], -10)).toBe(true)
  })

  it('a fine corsa lascia passare il gesto nella direzione senza spazio', () => {
    const inizio = nodo({ overflowX: 'auto', scrollWidth: 400, scrollLeft: 0 })
    expect(puoScorrere([inizio], -10)).toBe(false)
    expect(puoScorrere([inizio], 10)).toBe(true)
    const fine = nodo({ overflowX: 'scroll', scrollWidth: 400, scrollLeft: 300 })
    expect(puoScorrere([fine], 10)).toBe(false)
    expect(puoScorrere([fine], -10)).toBe(true)
  })

  it('overflow-x auto senza contenuto in eccesso non blocca', () => {
    expect(puoScorrere([nodo({ overflowX: 'auto' })], 10)).toBe(false)
  })

  it('overflow hidden o visible non blocca', () => {
    const largo = { scrollWidth: 400 }
    expect(puoScorrere([nodo({ overflowX: 'hidden', ...largo })], 10)).toBe(false)
    expect(puoScorrere([nodo({ overflowX: 'visible', ...largo })], 10)).toBe(false)
  })
})
