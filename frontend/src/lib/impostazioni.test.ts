import { describe, expect, it } from 'vitest'
import type { Modifica } from '../api'
import { riassuntoRegistro, SEZIONI_IMPOSTAZIONI, uscitaAudio } from './impostazioni'

const modifica = (quando: string, titolo: string, prima: unknown = null): Modifica => ({
  quando,
  scheda: titolo.toLowerCase(),
  prima,
  dopo: { titolo },
})

describe('SEZIONI_IMPOSTAZIONI', () => {
  it("l'indice segue l'ordine della pagina, avanzate e diagnostica in fondo", () => {
    expect(SEZIONI_IMPOSTAZIONI.map((s) => s.nome)).toEqual([
      'Ascolto',
      'Libreria',
      'Soundboard',
      'Temi',
      'Scorciatoie',
      'Avanzate',
      'Diagnostica del motore',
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

describe('uscitaAudio', () => {
  it('sul Mac rimanda al Centro di Controllo', () => {
    const u = uscitaAudio('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15')
    expect(u.valore).toBe('Quella scelta sul Mac')
    expect(u.nota).toContain('Centro di Controllo')
  })

  it('su Windows rimanda all\'altoparlante della barra delle applicazioni, senza parlare di Mac', () => {
    const u = uscitaAudio('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Edg/120.0')
    expect(u.valore).toBe('Quella predefinita di Windows')
    expect(u.nota).toContain('barra delle applicazioni')
    expect(`${u.valore} ${u.nota}`).not.toMatch(/Mac|Centro di Controllo/)
  })

  it('su Linux rimanda alle impostazioni audio del sistema', () => {
    const u = uscitaAudio('Mozilla/5.0 (X11; Linux x86_64) Firefox/120.0')
    expect(u.valore).toBe('Quella predefinita del sistema')
    expect(`${u.valore} ${u.nota}`).not.toMatch(/Mac|Windows/)
  })
})
