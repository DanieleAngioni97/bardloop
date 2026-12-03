import { describe, expect, it } from 'vitest'
import type { Modifica } from '../api'
import { riassuntoRegistro, SEZIONI_IMPOSTAZIONI } from './impostazioni'

const modifica = (quando: string, titolo: string, prima: unknown = null): Modifica => ({
  quando,
  scheda: titolo.toLowerCase(),
  prima,
  dopo: { titolo },
})

describe('SEZIONI_IMPOSTAZIONI', () => {
  it("l'indice segue l'ordine della pagina, avanzate in fondo", () => {
    expect(SEZIONI_IMPOSTAZIONI.map((s) => s.nome)).toEqual([
      'Ascolto',
      'Libreria',
      'Soundboard',
      'Scorciatoie',
      'Avanzate',
    ])
  })

  it('ogni sezione ha un id diverso per il link', () => {
    const id = SEZIONI_IMPOSTAZIONI.map((s) => s.id)
    expect(new Set(id).size).toBe(id.length)
  })
})

describe('riassuntoRegistro', () => {
  it('senza modifiche lo dice', () => {
    expect(riassuntoRegistro([])).toBe('Nessuna scheda salvata finora')
  })

  it("conta le modifiche e nomina l'ultima, in qualunque ordine arrivino", () => {
    const registro = [
      modifica('2026-12-02T17:10:00', 'Brano B', {}),
      modifica('2026-11-30T09:00:00', 'Brano E'),
      modifica('2026-12-01T12:00:00', 'Brano D'),
    ]
    expect(riassuntoRegistro(registro)).toBe(
      `3 salvataggi; l'ultimo: «Brano B», ${new Date('2026-12-02T17:10:00').toLocaleString('it-IT')}`,
    )
  })

  it('al singolare con un solo salvataggio', () => {
    expect(riassuntoRegistro([modifica('2026-12-02T17:10:00', 'Brano E')])).toMatch(/^1 salvataggio;/)
  })
})
