import { describe, expect, it } from 'vitest'
import { ELENCO_SCORCIATOIE, shortcutFor } from './shortcuts'

const key = (k: string, extra: Partial<Parameters<typeof shortcutFor>[0]> = {}) =>
  shortcutFor({ key: k, scrivendo: false, ctrl: false, meta: false, alt: false, ...extra })

describe('shortcutFor', () => {
  it('collega i tasti alle azioni del lettore', () => {
    expect(key(' ')).toBe('play-pausa')
    expect(key('m')).toBe('muto')
    expect(key('M')).toBe('muto')
    expect(key('ArrowUp')).toBe('volume-su')
    expect(key('ArrowDown')).toBe('volume-giu')
    expect(key('s')).toBe('sezione-successiva')
    expect(key('n')).toBe('brano-successivo')
  })

  it('frecce: sezione dopo o prima a fine giro; con Maiuscolo al prossimo giro', () => {
    expect(key('ArrowRight')).toBe('sezione-successiva-fine')
    expect(key('ArrowLeft')).toBe('sezione-precedente-fine')
    expect(key('ArrowRight', { shift: true })).toBe('sezione-successiva')
    expect(key('ArrowLeft', { shift: true })).toBe('sezione-precedente')
    expect(key('ArrowRight', { scrivendo: true })).toBeNull()
    expect(key('ArrowLeft', { alt: true })).toBeNull()
  })

  it('le frecce del lettore compaiono in Impostazioni', () => {
    const comandi = ELENCO_SCORCIATOIE.filter((s) => s.dove === 'Lettore ed editor, brano adaptive').map((s) => s.comando)
    expect(comandi).toEqual(['Freccia destra / sinistra', 'Maiuscolo + freccia destra / sinistra'])
  })

  it('spazio è sempre play/pausa, come nelle DAW, anche con un pulsante selezionato', () => {
    expect(key(' ')).toBe('play-pausa')
  })

  it('non interferisce con la scrittura nei campi di testo', () => {
    expect(key(' ', { scrivendo: true })).toBeNull()
    expect(key('m', { scrivendo: true })).toBeNull()
    expect(key('n', { scrivendo: true })).toBeNull()
  })

  it('lascia stare le combinazioni con i tasti modificatori e i tasti sconosciuti', () => {
    expect(key('s', { meta: true })).toBeNull()
    expect(key('m', { ctrl: true })).toBeNull()
    expect(key('n', { alt: true })).toBeNull()
    expect(key('x')).toBeNull()
  })
})

describe('staScrivendo', async () => {
  const { staScrivendo } = await import('./shortcuts')

  it('è scrittura solo nei campi di testo, non su pulsanti, caselle o barre', () => {
    expect(staScrivendo({ tag: 'INPUT', type: 'text', editable: false })).toBe(true)
    expect(staScrivendo({ tag: 'INPUT', type: 'search', editable: false })).toBe(true)
    expect(staScrivendo({ tag: 'INPUT', type: 'number', editable: false })).toBe(true)
    expect(staScrivendo({ tag: 'TEXTAREA', type: '', editable: false })).toBe(true)
    expect(staScrivendo({ tag: 'DIV', type: '', editable: true })).toBe(true)
    expect(staScrivendo({ tag: 'BUTTON', type: 'submit', editable: false })).toBe(false)
    expect(staScrivendo({ tag: 'INPUT', type: 'checkbox', editable: false })).toBe(false)
    expect(staScrivendo({ tag: 'INPUT', type: 'range', editable: false })).toBe(false)
    expect(staScrivendo({ tag: 'SELECT', type: '', editable: false })).toBe(false)
  })
})

describe('ELENCO_SCORCIATOIE', () => {
  it('descrive ogni tasto che shortcutFor riconosce, così Impostazioni non resta indietro', () => {
    const tastiera = ELENCO_SCORCIATOIE.filter((s) => s.tasto !== undefined)
    for (const s of tastiera) expect(key(s.tasto!)).toBe(s.azione)
    const azioni = new Set(tastiera.map((s) => s.azione))
    for (const k of [' ', 'm', 'ArrowUp', 'ArrowDown', 's', 'n']) expect(azioni.has(key(k)!)).toBe(true)
  })

  it('elenca anche il doppio clic dell\'editor', () => {
    expect(ELENCO_SCORCIATOIE.some((s) => s.comando === 'Doppio clic' && s.dove === 'Editor della scheda')).toBe(true)
  })
})

describe('comandoEditor', async () => {
  const { comandoEditor } = await import('./shortcuts')
  const tasto = (k: string, extra: Partial<Parameters<typeof comandoEditor>[0]> = {}) =>
    comandoEditor({ key: k, scrivendo: false, ctrl: false, meta: false, alt: false, shift: false, ...extra })

  it('annulla e ripeti con Cmd su Mac e Ctrl su Windows, anche scrivendo in un campo', () => {
    expect(tasto('z', { meta: true })).toBe('annulla')
    expect(tasto('z', { ctrl: true })).toBe('annulla')
    expect(tasto('Z', { meta: true, shift: true })).toBe('ripeti')
    expect(tasto('z', { ctrl: true, shift: true })).toBe('ripeti')
    expect(tasto('y', { ctrl: true })).toBe('ripeti')
    expect(tasto('z', { meta: true, scrivendo: true })).toBe('annulla')
  })

  it('tasti punto e virgola, separati: punto sospetto dopo e prima, non scrivendo', () => {
    expect(tasto('.')).toBe('sospetto-dopo')
    expect(tasto(',')).toBe('sospetto-prima')
    expect(tasto('.', { scrivendo: true })).toBeNull()
  })

  it('Cmd/Ctrl+S salva, anche scrivendo; la S da sola resta la sezione successiva', () => {
    expect(tasto('s', { meta: true })).toBe('salva')
    expect(tasto('s', { ctrl: true, scrivendo: true })).toBe('salva')
    expect(tasto('s')).toBeNull()
  })

  it('sezioni e cursore dalla tastiera, solo quando non si scrive', () => {
    expect(tasto('Delete')).toBe('elimina-sezione')
    expect(tasto('Backspace')).toBe('elimina-sezione')
    expect(tasto('Enter')).toBe('rinomina-sezione')
    expect(tasto('n')).toBe('nuova-sezione')
    expect(tasto('N', { shift: true })).toBeNull()
    expect(tasto('ArrowUp', { alt: true })).toBe('sezione-prima')
    expect(tasto('ArrowDown', { alt: true })).toBe('sezione-dopo')
    expect(tasto('ArrowLeft', { alt: true })).toBe('cursore-indietro')
    expect(tasto('ArrowRight', { alt: true })).toBe('cursore-avanti')
    expect(tasto('ArrowLeft', { alt: true, shift: true })).toBe('battito-indietro')
    expect(tasto('ArrowRight', { alt: true, shift: true })).toBe('battito-avanti')
    for (const k of ['Delete', 'Backspace', 'Enter', 'n']) expect(tasto(k, { scrivendo: true })).toBeNull()
    expect(tasto('ArrowUp', { alt: true, scrivendo: true })).toBeNull()
    expect(tasto('ArrowLeft', { alt: true, scrivendo: true })).toBeNull()
  })

  it('frecce di lato senza Alt restano il cambio di sezione del lettore', () => {
    expect(tasto('ArrowLeft')).toBeNull()
    expect(tasto('ArrowRight')).toBeNull()
    expect(tasto('ArrowLeft', { shift: true })).toBeNull()
    expect(tasto('ArrowRight', { shift: true })).toBeNull()
  })

  it('? apre e chiude il pannello delle scorciatoie', () => {
    expect(tasto('?', { shift: true })).toBe('aiuto')
    expect(tasto('?', { shift: true, scrivendo: true })).toBeNull()
  })

  it('su e giù senza Alt restano il volume del lettore', () => {
    expect(tasto('ArrowUp')).toBeNull()
    expect(tasto('ArrowDown')).toBeNull()
  })

  it('senza Cmd o Ctrl la Z non annulla', () => {
    expect(tasto('z')).toBeNull()
    expect(tasto('z', { alt: true })).toBeNull()
  })

  it('compare tra le scorciatoie dell\'editor in Impostazioni', () => {
    const editor = ELENCO_SCORCIATOIE.filter((s) => s.dove === 'Editor della scheda').map((s) => s.descrizione)
    expect(editor).toContain('Annulla l\'ultima modifica')
    expect(editor).toContain('Ripete la modifica annullata')
    expect(editor).toContain('Salva la scheda')
    expect(editor).toContain('Nuova sezione al cursore')
    expect(editor).toContain('Elimina la sezione selezionata')
  })
})

describe('ELENCO_SCORCIATOIE della soundboard', () => {
  it('elenca i tasti dei riquadri ed Esc, che la soundboard gestisce da sé', () => {
    const soundboard = ELENCO_SCORCIATOIE.filter((s) => s.dove.startsWith('Soundboard')).map((s) => s.comando)
    expect(soundboard).toEqual(['Tasto sul riquadro', 'Esc', 'Maiuscolo + Esc'])
  })
})
