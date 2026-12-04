import { describe, expect, it } from 'vitest'
import {
  chiaveDa,
  etichettaTasto,
  filtraScorciatoie,
  GRUPPI_SCORCIATOIE,
  SCORCIATOIE,
  sistemaDa,
  tastiDi,
  type Sistema,
  type VoceScorciatoia,
} from './scorciatoie'
import { AZIONI_LETTORE, COMANDI_EDITOR, comandoEditor, shortcutFor } from './shortcuts'

const SISTEMI: Sistema[] = ['mac', 'altro']

/** Il tasto premuto che corrisponde a una combinazione dell'elenco, come lo vedrebbe il browser. */
function evento(combinazione: string, sistema: Sistema) {
  const pezzi = combinazione.split('+')
  const e = { key: '', scrivendo: false, ctrl: false, meta: false, alt: false, shift: false }
  for (const p of pezzi) {
    if (p === 'Mod') {
      if (sistema === 'mac') e.meta = true
      else e.ctrl = true
    } else if (p === 'Ctrl') e.ctrl = true
    else if (p === 'Alt') e.alt = true
    else if (p === 'Maiusc') e.shift = true
    else e.key = chiaveDa(p)!
  }
  return e
}

const GESTI = ['Clic', 'Doppio clic', 'Clic destro', 'Trascina', 'Swipe a destra', 'Swipe a sinistra']
const conGesto = (combinazione: string) => combinazione.split('+').some((t) => GESTI.includes(t))

describe('GRUPPI_SCORCIATOIE', () => {
  it('raggruppa per uso: lettore, editor in quattro gruppi, soundboard, navigazione', () => {
    const titoli = GRUPPI_SCORCIATOIE.map((g) => g.titolo)
    for (const t of [
      'Riproduzione',
      'Editor: onda e cursore',
      'Editor: marcatori di tempo e griglia',
      'Editor: tratti e analisi',
      'Editor: sezioni',
      'Editor: annulla, ripeti e salva',
      'Navigazione',
      'Soundboard',
    ]) {
      expect(titoli).toContain(t)
    }
  })

  it('non ha gruppi vuoti né voci con un gruppo che non esiste', () => {
    const id = new Set<string>(GRUPPI_SCORCIATOIE.map((g) => g.id))
    expect(id.size).toBe(GRUPPI_SCORCIATOIE.length)
    for (const v of SCORCIATOIE) expect(id.has(v.gruppo), v.descrizione).toBe(true)
    for (const g of GRUPPI_SCORCIATOIE) expect(SCORCIATOIE.some((v) => v.gruppo === g.id), g.titolo).toBe(true)
  })
})

describe('SCORCIATOIE e i gestori di tastiera', () => {
  it('ogni tasto dell\'elenco fa ciò che dice, su Mac e su Windows/Linux', () => {
    for (const v of SCORCIATOIE) {
      for (const sistema of SISTEMI) {
        for (const c of v.tasti.filter((t) => !conGesto(t))) {
          const e = evento(c, sistema)
          if (v.azione) expect(shortcutFor(e), `${c}: ${v.descrizione}`).toBe(v.azione)
          if (v.comando) expect(comandoEditor(e), `${c}: ${v.descrizione}`).toBe(v.comando)
        }
      }
    }
  })

  it('ogni azione del lettore e ogni comando dell\'editor sta nell\'elenco', () => {
    for (const a of AZIONI_LETTORE) expect(SCORCIATOIE.some((v) => v.azione === a), a).toBe(true)
    for (const c of COMANDI_EDITOR) expect(SCORCIATOIE.some((v) => v.comando === c), c).toBe(true)
  })

  it('usa solo tasti e gesti che l\'interfaccia sa mostrare', () => {
    for (const v of SCORCIATOIE) {
      expect(v.tasti.length, v.descrizione).toBeGreaterThan(0)
      for (const c of v.tasti) {
        for (const t of c.split('+')) {
          const noto =
            GESTI.includes(t) || ['Mod', 'Ctrl', 'Alt', 'Maiusc', 'Tasto del riquadro'].includes(t) || chiaveDa(t) !== null
          expect(noto, `«${t}» in «${c}»`).toBe(true)
        }
      }
    }
  })

  it('una voce con tasti da tastiera dice quale comando fa partire, tranne Esc e i riquadri', () => {
    const senza = SCORCIATOIE.filter((v) => !v.azione && !v.comando && v.tasti.some((c) => !conGesto(c)))
    expect(senza.map((v) => v.tasti[0]).sort()).toEqual(['Esc', 'Esc', 'Maiusc+Esc', 'Tasto del riquadro'].sort())
  })
})

describe('SCORCIATOIE: il contenuto vero', () => {
  const trova = (gruppo: string, tasto: string) =>
    SCORCIATOIE.find((v) => v.gruppo === gruppo && v.tasti.includes(tasto))

  it('i marcatori di tempo: scegliere, togliere con Canc, Alt+clic e doppio clic sul rombo', () => {
    expect(trova('editor-marcatori', 'Clic')?.descrizione).toMatch(/rombo/)
    const canc = SCORCIATOIE.find((v) => v.gruppo === 'editor-marcatori' && v.tasti.includes('Canc'))
    expect(canc?.tasti).toEqual(['Canc', 'Backspace'])
    expect(canc?.descrizione).toMatch(/marcatore/)
    expect(trova('editor-marcatori', 'Alt+Clic')?.descrizione).toMatch(/subito/)
    expect(trova('editor-marcatori', 'Doppio clic')?.descrizione).toMatch(/rombo/)
  })

  it('l\'onda: il doppio clic suona da lì in adaptive, Spazio è play/pausa', () => {
    expect(trova('editor-onda', 'Doppio clic')?.descrizione).toMatch(/suona da lì in adaptive/)
    expect(trova('editor-onda', 'Spazio')?.descrizione).toMatch(/play/i)
  })

  it('i tratti: Maiusc+clic seleziona il tratto tra il cursore e il punto', () => {
    expect(trova('editor-tratti', 'Maiusc+Clic')?.descrizione).toMatch(/tratto/)
  })

  it('annulla, ripeti e salva con Cmd o Ctrl; Ctrl+Y ripete su Windows', () => {
    expect(trova('editor-modifica', 'Mod+Z')?.comando).toBe('annulla')
    expect(trova('editor-modifica', 'Mod+S')?.comando).toBe('salva')
    expect(SCORCIATOIE.find((v) => v.comando === 'ripeti')?.tasti).toEqual(['Mod+Maiusc+Z', 'Ctrl+Y'])
  })

  it('la navigazione: swipe a due dita e «?» che apre queste scorciatoie', () => {
    expect(trova('navigazione', 'Swipe a destra')?.descrizione).toMatch(/indietro|precedente/i)
    expect(trova('navigazione', 'Swipe a sinistra')?.descrizione).toMatch(/avanti/i)
    expect(trova('navigazione', '?')?.comando).toBe('aiuto')
  })

  it('la soundboard: tasti dei riquadri ed Esc', () => {
    const tasti = SCORCIATOIE.filter((v) => v.gruppo === 'soundboard').map((v) => v.tasti[0])
    expect(tasti).toEqual(['Tasto del riquadro', 'Esc', 'Maiusc+Esc'])
  })
})

describe('sistemaDa e etichettaTasto', () => {
  it('riconosce il Mac dallo user agent', () => {
    expect(sistemaDa('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15')).toBe('mac')
    expect(sistemaDa('Mozilla/5.0 (Windows NT 10.0; Win64; x64)')).toBe('altro')
    expect(sistemaDa('Mozilla/5.0 (X11; Linux x86_64)')).toBe('altro')
  })

  it('Cmd e Option su Mac, Ctrl e Alt su Windows e Linux', () => {
    expect(etichettaTasto('Mod', 'mac')).toBe('Cmd')
    expect(etichettaTasto('Mod', 'altro')).toBe('Ctrl')
    expect(etichettaTasto('Alt', 'mac')).toBe('Option')
    expect(etichettaTasto('Alt', 'altro')).toBe('Alt')
    expect(etichettaTasto('Maiusc', 'mac')).toBe('Maiusc')
    expect(etichettaTasto('Spazio', 'altro')).toBe('Spazio')
    expect(etichettaTasto('Z', 'mac')).toBe('Z')
  })
})

describe('tastiDi', () => {
  it('scrive il primo modo di fare un comando dell\'editor, coi tasti del sistema', () => {
    expect(tastiDi('annulla', 'mac')).toBe('Cmd+Z')
    expect(tastiDi('ripeti', 'altro')).toBe('Ctrl+Maiusc+Z')
    expect(tastiDi('cursore-indietro', 'mac')).toBe('Option+←')
    expect(tastiDi('aiuto', 'altro')).toBe('?')
  })
})

describe('chiaveDa', () => {
  it('traduce i nomi dei tasti in KeyboardEvent.key', () => {
    expect(chiaveDa('Spazio')).toBe(' ')
    expect(chiaveDa('Canc')).toBe('Delete')
    expect(chiaveDa('Invio')).toBe('Enter')
    expect(chiaveDa('Esc')).toBe('Escape')
    expect(chiaveDa('→')).toBe('ArrowRight')
    expect(chiaveDa('↑')).toBe('ArrowUp')
    expect(chiaveDa('Z')).toBe('Z')
    expect(chiaveDa('?')).toBe('?')
  })

  it('non conosce i gesti né frasi', () => {
    expect(chiaveDa('Doppio clic')).toBeNull()
    expect(chiaveDa('Tasto qualsiasi')).toBeNull()
  })
})

describe('filtraScorciatoie', () => {
  const voci: VoceScorciatoia[] = [
    { gruppo: 'riproduzione', tasti: ['Spazio'], descrizione: 'Play / pausa' },
    { gruppo: 'editor-modifica', tasti: ['Mod+Z'], descrizione: 'Annulla l\'ultima modifica' },
    { gruppo: 'editor-sezioni', tasti: ['N'], descrizione: 'Nuova sezione al cursore' },
  ]

  it('senza testo restituisce tutto', () => {
    expect(filtraScorciatoie(voci, '  ', 'mac')).toEqual(voci)
  })

  it('cerca nella descrizione, senza badare a maiuscole e accenti', () => {
    expect(filtraScorciatoie(voci, 'ANNULLA', 'mac').map((v) => v.tasti[0])).toEqual(['Mod+Z'])
    expect(filtraScorciatoie(voci, 'cosi nuova', 'mac')).toEqual([])
    expect(filtraScorciatoie(voci, 'sezione', 'mac').map((v) => v.tasti[0])).toEqual(['N'])
  })

  it('cerca anche nei tasti, come sono scritti sul sistema in uso', () => {
    expect(filtraScorciatoie(voci, 'cmd', 'mac').map((v) => v.tasti[0])).toEqual(['Mod+Z'])
    expect(filtraScorciatoie(voci, 'cmd', 'altro')).toEqual([])
    expect(filtraScorciatoie(voci, 'ctrl+z', 'altro').map((v) => v.tasti[0])).toEqual(['Mod+Z'])
  })

  it('cerca nel titolo del gruppo', () => {
    expect(filtraScorciatoie(voci, 'riproduzione', 'mac').map((v) => v.tasti[0])).toEqual(['Spazio'])
  })
})
