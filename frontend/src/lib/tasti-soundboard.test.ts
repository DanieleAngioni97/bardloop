import { describe, expect, it } from 'vitest'
import { chiaveDa, SCORCIATOIE, type Sistema } from './scorciatoie'
import { TASTI_RIQUADRI } from './soundboard'
import {
  AZIONI_SOUNDBOARD,
  etichetteTasto,
  gestoreTastiSoundboard,
  righePannelloTasti,
  scritturaBreve,
  type ContestoTasti,
  type TastoPremuto,
} from './tasti-soundboard'

const modifica: ContestoTasti = { momento: 'modifica', selezionato: 's1', scrivendo: false, stratoAperto: false, fuocoSuPulsante: false }
const suona: ContestoTasti = { ...modifica, momento: 'suona' }

const tasto = (key: string, extra: Partial<TastoPremuto> = {}): TastoPremuto => ({
  key,
  ctrlKey: false,
  metaKey: false,
  altKey: false,
  shiftKey: false,
  ...extra,
})

/** Il tasto premuto che corrisponde a una combinazione dell'elenco, come lo vedrebbe il browser. */
function premuto(combinazione: string, sistema: Sistema): TastoPremuto {
  const e = tasto('')
  for (const p of combinazione.split('+')) {
    if (p === 'Mod') {
      if (sistema === 'mac') e.metaKey = true
      else e.ctrlKey = true
    } else if (p === 'Ctrl') e.ctrlKey = true
    else if (p === 'Alt') e.altKey = true
    else if (p === 'Maiusc') e.shiftKey = true
    else e.key = chiaveDa(p)!
  }
  return e
}

describe('gestoreTastiSoundboard', () => {
  it('Mod+E passa da Suona a Modifica, su Mac e altrove, in tutti e due i momenti', () => {
    for (const c of [suona, modifica]) {
      expect(gestoreTastiSoundboard(tasto('e', { metaKey: true }), c)?.azione).toBe('passa-momento')
      expect(gestoreTastiSoundboard(tasto('E', { ctrlKey: true }), c)?.azione).toBe('passa-momento')
    }
  })

  it('Mod+E vale anche scrivendo e con un pannello aperto; con Maiusc o Alt no', () => {
    expect(gestoreTastiSoundboard(tasto('e', { metaKey: true }), { ...modifica, scrivendo: true })?.azione).toBe('passa-momento')
    expect(gestoreTastiSoundboard(tasto('e', { metaKey: true }), { ...modifica, stratoAperto: true })?.azione).toBe('passa-momento')
    expect(gestoreTastiSoundboard(tasto('E', { metaKey: true, shiftKey: true }), modifica)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('e', { metaKey: true, altKey: true }), modifica)).toBeNull()
  })

  it('la lettera E da sola non è di questo gestore: resta il tasto di un riquadro', () => {
    expect(gestoreTastiSoundboard(tasto('e'), suona)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('e'), modifica)).toBeNull()
  })

  it('Mod+Z annulla, Mod+Maiusc+Z e Ctrl+Y ripristinano, in tutti e due i momenti', () => {
    for (const c of [suona, modifica]) {
      expect(gestoreTastiSoundboard(tasto('z', { metaKey: true }), c)?.azione).toBe('annulla-modifica')
      expect(gestoreTastiSoundboard(tasto('z', { ctrlKey: true }), c)?.azione).toBe('annulla-modifica')
      expect(gestoreTastiSoundboard(tasto('Z', { metaKey: true, shiftKey: true }), c)?.azione).toBe('ripristina-modifica')
      expect(gestoreTastiSoundboard(tasto('y', { ctrlKey: true }), c)?.azione).toBe('ripristina-modifica')
    }
  })

  it('scrivendo in un campo, annulla e ripristina restano al campo', () => {
    const scrive = { ...modifica, scrivendo: true }
    expect(gestoreTastiSoundboard(tasto('z', { metaKey: true }), scrive)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('Z', { metaKey: true, shiftKey: true }), scrive)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('?', { shiftKey: true }), scrive)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('Delete'), scrive)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('ArrowLeft', { altKey: true }), scrive)).toBeNull()
  })

  it('«?» apre e chiude l\'elenco dei tasti, anche col pannello già aperto', () => {
    expect(gestoreTastiSoundboard(tasto('?', { shiftKey: true }), suona)?.azione).toBe('apri-tasti')
    expect(gestoreTastiSoundboard(tasto('?'), modifica)?.azione).toBe('apri-tasti')
    expect(gestoreTastiSoundboard(tasto('?'), { ...modifica, stratoAperto: true })?.azione).toBe('apri-tasti')
    expect(gestoreTastiSoundboard(tasto('?', { metaKey: true }), modifica)).toBeNull()
  })

  it('Mod+D duplica il suono selezionato, solo in Modifica e solo se c\'è una selezione', () => {
    expect(gestoreTastiSoundboard(tasto('d', { metaKey: true }), modifica)).toEqual({ azione: 'duplica-suono', suono: 's1' })
    expect(gestoreTastiSoundboard(tasto('d', { ctrlKey: true }), modifica)?.azione).toBe('duplica-suono')
    expect(gestoreTastiSoundboard(tasto('d', { metaKey: true }), suona)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('d', { metaKey: true }), { ...modifica, selezionato: null })).toBeNull()
  })

  it('Canc e Backspace eliminano il suono selezionato, solo in Modifica', () => {
    expect(gestoreTastiSoundboard(tasto('Delete'), modifica)).toEqual({ azione: 'elimina-suono', suono: 's1' })
    expect(gestoreTastiSoundboard(tasto('Backspace'), modifica)?.azione).toBe('elimina-suono')
    expect(gestoreTastiSoundboard(tasto('Delete'), suona)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('Delete'), { ...modifica, selezionato: null })).toBeNull()
    expect(gestoreTastiSoundboard(tasto('Delete'), { ...modifica, stratoAperto: true })).toBeNull()
  })

  it('Invio rinomina il suono selezionato, ma non se il fuoco è su un pulsante, che con Invio fa il suo clic', () => {
    expect(gestoreTastiSoundboard(tasto('Enter'), modifica)).toEqual({ azione: 'rinomina-suono', suono: 's1' })
    expect(gestoreTastiSoundboard(tasto('Enter'), { ...modifica, fuocoSuPulsante: true })).toBeNull()
    expect(gestoreTastiSoundboard(tasto('Enter'), suona)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('Enter'), { ...modifica, selezionato: null })).toBeNull()
  })

  it('Alt+frecce sposta la selezione, anche senza nessun suono selezionato', () => {
    const verso = { ArrowLeft: 'sinistra', ArrowRight: 'destra', ArrowUp: 'su', ArrowDown: 'giu' } as const
    for (const [key, direzione] of Object.entries(verso)) {
      expect(gestoreTastiSoundboard(tasto(key, { altKey: true }), modifica)).toEqual({ azione: 'seleziona-suono', direzione })
      expect(gestoreTastiSoundboard(tasto(key, { altKey: true }), { ...modifica, selezionato: null })?.azione).toBe('seleziona-suono')
    }
  })

  it('Alt+Maiusc+frecce sposta il suono selezionato, e serve una selezione', () => {
    const e = tasto('ArrowRight', { altKey: true, shiftKey: true })
    expect(gestoreTastiSoundboard(e, modifica)).toEqual({ azione: 'sposta-suono', direzione: 'destra', suono: 's1' })
    expect(gestoreTastiSoundboard(e, { ...modifica, selezionato: null })).toBeNull()
  })

  it('le frecce da sole e con Mod restano al lettore, e in Suona Alt+frecce non fa niente', () => {
    for (const key of ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown']) {
      expect(gestoreTastiSoundboard(tasto(key), modifica)).toBeNull()
      expect(gestoreTastiSoundboard(tasto(key, { shiftKey: true }), modifica)).toBeNull()
      expect(gestoreTastiSoundboard(tasto(key, { altKey: true }), suona)).toBeNull()
      expect(gestoreTastiSoundboard(tasto(key, { altKey: true, metaKey: true }), modifica)).toBeNull()
    }
  })

  it('con un pannello aperto i tasti di Modifica non scattano', () => {
    const strato = { ...modifica, stratoAperto: true }
    expect(gestoreTastiSoundboard(tasto('d', { metaKey: true }), strato)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('Enter'), strato)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('ArrowLeft', { altKey: true }), strato)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('z', { metaKey: true }), strato)?.azione).toBe('annulla-modifica')
  })

  it('Mod+C, Mod+V, Mod+A, Mod+R e F5 non sono mai presi: sono del sistema', () => {
    for (const k of ['c', 'v', 'a', 'r']) {
      expect(gestoreTastiSoundboard(tasto(k, { metaKey: true }), modifica), `Mod+${k}`).toBeNull()
      expect(gestoreTastiSoundboard(tasto(k, { ctrlKey: true }), modifica), `Ctrl+${k}`).toBeNull()
    }
    expect(gestoreTastiSoundboard(tasto('F5'), modifica)).toBeNull()
  })

  it('Esc non è di questo gestore: sfuma e chiude i menu già altrove', () => {
    expect(gestoreTastiSoundboard(tasto('Escape'), modifica)).toBeNull()
    expect(gestoreTastiSoundboard(tasto('Escape', { shiftKey: true }), suona)).toBeNull()
  })
})

describe("il gestore e l'elenco unico delle scorciatoie", () => {
  const soundboard = SCORCIATOIE.filter((v) => v.soundboard)

  it('ogni tasto dell\'elenco con un\'azione della soundboard la fa davvero, su Mac e altrove', () => {
    expect(soundboard.length).toBeGreaterThan(0)
    for (const v of soundboard) {
      for (const sistema of ['mac', 'altro'] as const) {
        for (const c of v.tasti.filter((t) => t.split('+').every((p) => chiaveDa(p) !== null || ['Mod', 'Ctrl', 'Alt', 'Maiusc'].includes(p)))) {
          expect(gestoreTastiSoundboard(premuto(c, sistema), modifica)?.azione, `${c} (${sistema}): ${v.descrizione}`).toBe(v.soundboard)
        }
      }
    }
  })

  it('ogni azione del gestore sta nell\'elenco', () => {
    for (const a of AZIONI_SOUNDBOARD) expect(soundboard.some((v) => v.soundboard === a), a).toBe(true)
  })

  it('le voci della soundboard hanno un momento: ovunque, in Suona o in Modifica', () => {
    for (const v of SCORCIATOIE.filter((x) => x.gruppo === 'soundboard')) {
      expect(['ovunque', 'suona', 'modifica'], v.descrizione).toContain(v.momento)
    }
  })
})

describe('etichetteTasto', () => {
  it('Mod è ⌘ sul Mac e Ctrl altrove; Alt è Option sul Mac', () => {
    expect(etichetteTasto('Mod+Maiusc+Z', 'mac')).toEqual(['⌘', 'Maiusc', 'Z'])
    expect(etichetteTasto('Mod+Maiusc+Z', 'altro')).toEqual(['Ctrl', 'Maiusc', 'Z'])
    expect(etichetteTasto('Alt+Maiusc+←', 'mac')).toEqual(['Option', 'Maiusc', '←'])
    expect(etichetteTasto('Alt+Maiusc+←', 'altro')).toEqual(['Alt', 'Maiusc', '←'])
    expect(etichetteTasto('Canc', 'mac')).toEqual(['Canc'])
  })
})

describe('scritturaBreve', () => {
  it('il tasto di un\'azione come si legge in un menu: ⌘D sul Mac, Ctrl+D altrove', () => {
    expect(scritturaBreve('duplica-suono', 'mac')).toBe('⌘D')
    expect(scritturaBreve('duplica-suono', 'altro')).toBe('Ctrl+D')
    expect(scritturaBreve('passa-momento', 'mac')).toBe('⌘E')
    expect(scritturaBreve('passa-momento', 'altro')).toBe('Ctrl+E')
  })

  it('di un\'azione con un gesto e un tasto sceglie il tasto', () => {
    expect(scritturaBreve('rinomina-suono', 'mac')).toBe('Invio')
    expect(scritturaBreve('elimina-suono', 'altro')).toBe('Canc')
  })

  it('un\'azione senza voce non ha tasto', () => {
    expect(scritturaBreve('niente' as never, 'mac')).toBe('')
  })
})

describe('righePannelloTasti', () => {
  const sezioni = (sistema: Sistema) => righePannelloTasti(sistema)
  const righe = (sistema: Sistema, id: string) => sezioni(sistema).find((s) => s.id === id)!.righe

  it('tre sezioni, nell\'ordine del pannello: ovunque, in Suona, in Modifica', () => {
    expect(sezioni('mac').map((s) => s.id)).toEqual(['ovunque', 'suona', 'modifica'])
    expect(sezioni('mac').map((s) => s.titolo)).toEqual(['Ovunque', 'In Suona', 'In Modifica'])
    expect(sezioni('mac').map((s) => s.nota)).toEqual([undefined, 'il clic lancia', 'niente suona'])
  })

  it('«Ovunque» ha Esc (sfuma), Maiusc+Esc (ferma), Mod+E e «?»', () => {
    const r = righe('mac', 'ovunque')
    expect(r.map((x) => x.modi.map((m) => m.tasti.join('+')))).toEqual([['Esc'], ['Maiusc+Esc'], ['⌘+E'], ['?']])
    expect(r[0].descrizione).toMatch(/sfuma/i)
    expect(r[1].descrizione).toMatch(/ferma/i)
  })

  it('in Suona: il tasto del riquadro dal primo all\'ultimo, il clic e il clic destro', () => {
    const r = righe('altro', 'suona')
    expect(r).toHaveLength(3)
    expect(r[0].modi[0]).toEqual({
      tasti: [TASTI_RIQUADRI[0].toUpperCase()],
      fino: TASTI_RIQUADRI[TASTI_RIQUADRI.length - 1].toUpperCase(),
    })
    expect(r[1].modi).toEqual([{ tasti: [], testo: 'Clic' }])
    expect(r[2].modi).toEqual([{ tasti: [], testo: 'Clic destro' }])
    expect(r[2].descrizione).toMatch(/Modifica…/)
  })

  it('in Modifica: i gesti come testo, Alt+trascina con il tasto Alt, le frecce in un tasto solo', () => {
    const r = righe('altro', 'modifica')
    const per = (testo: RegExp) => r.find((x) => testo.test(x.descrizione))!
    expect(per(/^Rinomina/).modi).toEqual([
      { tasti: [], testo: 'Doppio clic' },
      { tasti: ['Invio'] },
    ])
    const duplica = r.filter((x) => x.descrizione === 'Duplica').map((x) => x.modi)
    expect(duplica).toEqual([[{ tasti: ['Alt'], testo: 'trascina' }], [{ tasti: ['Ctrl', 'D'] }]])
    expect(per(/selezione/).modi).toEqual([{ tasti: ['Alt', '← ↑ → ↓'] }])
    expect(per(/Sposta il suono/).modi).toEqual([{ tasti: ['Alt', 'Maiusc', '← ↑ → ↓'] }])
    expect(per(/^Elimina/).modi).toEqual([{ tasti: ['Canc'] }, { tasti: ['Backspace'] }])
    expect(per(/^Annulla/).modi).toEqual([{ tasti: ['Ctrl', 'Z'] }])
  })

  it('Ctrl+Y compare solo fuori dal Mac', () => {
    const ripristina = (s: Sistema) => righe(s, 'modifica').find((x) => x.descrizione === 'Ripristina')!
    expect(ripristina('mac').modi).toEqual([{ tasti: ['⌘', 'Maiusc', 'Z'] }])
    expect(ripristina('altro').modi).toEqual([{ tasti: ['Ctrl', 'Maiusc', 'Z'] }, { tasti: ['Ctrl', 'Y'] }])
  })
})
