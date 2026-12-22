import { describe, expect, it } from 'vitest'
import { ricetteTempo, testoRicetta } from './guida-tempo'
import { tastiDi, type Sistema } from './scorciatoie'

const SISTEMI: Sistema[] = ['mac', 'altro']

describe('guida rapida al tempo', () => {
  it('ha una ricetta per ogni cosa che si fa col tempo', () => {
    expect(ricetteTempo('mac').map((r) => r.id)).toEqual([
      'netto',
      'rampa',
      'graduale',
      'metro',
      'stira',
      'bpm-tratto',
      'tap',
      'doppio-meta',
      'uno',
      'menu',
    ])
  })

  it('ogni ricetta ha un titolo e sta in una riga di testo', () => {
    for (const sistema of SISTEMI) {
      for (const r of ricetteTempo(sistema)) {
        expect(r.titolo.length, r.id).toBeGreaterThan(3)
        const testo = testoRicetta(r)
        expect(testo.length, r.id).toBeGreaterThan(20)
        expect(testo.length, r.id).toBeLessThanOrEqual(200)
        expect(testo, r.id).not.toContain('\n')
      }
    }
  })

  const ricetta = (id: string, sistema: Sistema) => ricetteTempo(sistema).find((r) => r.id === id)!

  it('nomina i pulsanti come si chiamano nell\'editor', () => {
    expect(testoRicetta(ricetta('rampa', 'mac'))).toMatch(/Rampa/)
    expect(testoRicetta(ricetta('rampa', 'mac'))).toMatch(/BPM di arrivo/)
    expect(testoRicetta(ricetta('graduale', 'mac'))).toMatch(/graduale/)
    expect(testoRicetta(ricetta('metro', 'mac'))).toMatch(/battuta/)
    expect(testoRicetta(ricetta('stira', 'mac'))).toMatch(/rombo/)
    expect(testoRicetta(ricetta('bpm-tratto', 'mac'))).toMatch(/BPM dal tratto/)
    expect(testoRicetta(ricetta('doppio-meta', 'mac'))).toMatch(/×2/)
    expect(testoRicetta(ricetta('doppio-meta', 'mac'))).toMatch(/÷2/)
    expect(testoRicetta(ricetta('uno', 'mac'))).toMatch(/L'uno è qui/)
    expect(testoRicetta(ricetta('menu', 'mac'))).toMatch(/destro/)
  })

  it('i tasti vengono dall\'elenco unico, col nome giusto per il sistema', () => {
    for (const sistema of SISTEMI) {
      const tap = ricetta('tap', sistema)
      expect(tap.parti).toContainEqual({ tasto: tastiDi('tap-tempo', sistema) })
      const menu = ricetta('menu', sistema)
      expect(menu.parti).toContainEqual({ tasto: tastiDi('elimina-sezione', sistema) })
    }
    expect(testoRicetta(ricetta('tap', 'mac'))).toMatch(/\bT\b/)
  })

  it('nessun tasto scritto a mano nei testi: Cmd, Ctrl, Alt, Canc e Spazio stanno solo nei pezzi tasto', () => {
    for (const sistema of SISTEMI) {
      for (const r of ricetteTempo(sistema)) {
        const solo = r.parti.filter((p): p is string => typeof p === 'string').join('')
        expect(solo, r.id).not.toMatch(/\b(Cmd|Ctrl|Option|Alt|Canc|Spazio)\b/)
      }
    }
  })
})
