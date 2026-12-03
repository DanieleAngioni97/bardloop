import { describe, expect, it } from 'vitest'
import { dentroLaFinestra } from './menu'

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
