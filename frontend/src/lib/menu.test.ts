import { describe, expect, it } from 'vitest'
import { dentroLaFinestra, VOCI_MENU, voceAttivabile, voceDopoTasto, voceIniziale } from './menu'

const finestra = { larghezza: 1000, altezza: 800 }
const menu = { larghezza: 240, altezza: 300 }

describe('dentroLaFinestra', () => {
  it('apre la tendina dove punta il mouse se c’è spazio', () => {
    expect(dentroLaFinestra({ x: 100, y: 200 }, menu, finestra)).toEqual({ x: 100, y: 200 })
  })

  it('vicino al bordo destro la apre a sinistra del puntatore', () => {
    expect(dentroLaFinestra({ x: 900, y: 200 }, menu, finestra)).toEqual({ x: 660, y: 200 })
  })

  it('vicino al fondo la apre sopra il puntatore', () => {
    expect(dentroLaFinestra({ x: 100, y: 700 }, menu, finestra)).toEqual({ x: 100, y: 400 })
  })

  it('se non entra né sopra né sotto resta attaccata ai bordi della finestra', () => {
    expect(dentroLaFinestra({ x: 100, y: 200 }, { larghezza: 240, altezza: 900 }, finestra)).toEqual({ x: 100, y: 8 })
  })
})

describe('voceDopoTasto', () => {
  const attive = [true, false, true, true]

  it('Giù e Su scorrono le voci attive, saltando le spente, e ricominciano dall’altra parte', () => {
    expect(voceDopoTasto('ArrowDown', 0, attive)).toBe(2)
    expect(voceDopoTasto('ArrowDown', 3, attive)).toBe(0)
    expect(voceDopoTasto('ArrowUp', 2, attive)).toBe(0)
    expect(voceDopoTasto('ArrowUp', 0, attive)).toBe(3)
  })

  it('senza una voce a fuoco Giù va alla prima e Su all’ultima', () => {
    expect(voceDopoTasto('ArrowDown', -1, attive)).toBe(0)
    expect(voceDopoTasto('ArrowUp', -1, attive)).toBe(3)
  })

  it('Home e Fine vanno alla prima e all’ultima voce attiva', () => {
    expect(voceDopoTasto('Home', 2, [false, true, true])).toBe(1)
    expect(voceDopoTasto('End', 1, [true, true, false])).toBe(1)
  })

  it('un altro tasto, o nessuna voce attiva, non muove niente', () => {
    expect(voceDopoTasto('a', 0, attive)).toBeNull()
    expect(voceDopoTasto('ArrowDown', 0, [false, false])).toBeNull()
  })
})

describe('voci della tendina', () => {
  const attiva = { disabled: false, ariaDisabled: null }
  const spenta = { disabled: false, ariaDisabled: 'true' }
  const morta = { disabled: true, ariaDisabled: null }

  it('il selettore prende menuitem, menuitemradio e menuitemcheckbox', () => {
    expect(VOCI_MENU).toBe('[role^="menuitem"]')
  })

  it('una voce spenta con aria-disabled o disabled non è attivabile', () => {
    expect(voceAttivabile(attiva)).toBe(true)
    expect(voceAttivabile(spenta)).toBe(false)
    expect(voceAttivabile(morta)).toBe(false)
  })

  it('il fuoco iniziale va sulla prima voce attivabile', () => {
    expect(voceIniziale([spenta, morta, attiva, attiva])).toBe(2)
    expect(voceIniziale([attiva])).toBe(0)
  })

  it('con tutte le voci spente il fuoco va sulla prima raggiungibile (si legge il motivo)', () => {
    expect(voceIniziale([morta, spenta, spenta])).toBe(1)
  })

  it('senza voci raggiungibili non c’è fuoco iniziale', () => {
    expect(voceIniziale([])).toBeNull()
    expect(voceIniziale([morta])).toBeNull()
  })
})
