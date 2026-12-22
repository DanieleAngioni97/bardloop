import { describe, expect, it } from 'vitest'
import app from '../App.tsx?raw'
import { attiviInsieme, contestoDi, normalizzaTasto, tastiDelLettore, trovaCollisioni } from './collisioni-scorciatoie'
import { SCORCIATOIE, type VoceScorciatoia } from './scorciatoie'
import { TASTI_RIQUADRI } from './soundboard'

const voce = (v: Partial<VoceScorciatoia> & Pick<VoceScorciatoia, 'tasti'>): VoceScorciatoia => ({
  gruppo: 'riproduzione',
  descrizione: 'prova',
  ...v,
})

describe('contesti', () => {
  it('lettore, editor e soundboard: da cosa si riconoscono', () => {
    expect(contestoDi(voce({ tasti: ['M'], azione: 'muto' }))).toBe('lettore')
    expect(contestoDi(voce({ gruppo: 'editor-sezioni', tasti: ['N'], comando: 'nuova-sezione' }))).toBe('editor')
    // «?» sta tra i gruppi di navigazione ma vale solo nell'editor
    expect(contestoDi(voce({ gruppo: 'navigazione', tasti: ['?'], comando: 'aiuto' }))).toBe('editor')
    expect(contestoDi(voce({ gruppo: 'soundboard', tasti: ['Esc'] }))).toBe('soundboard')
    expect(contestoDi(voce({ gruppo: 'elenchi', tasti: ['Esc'] }))).toBe('lettore')
  })

  it('un menu aperto ha il suo contesto, dichiarato dalla voce', () => {
    expect(contestoDi(voce({ gruppo: 'elenchi', tasti: ['↓'], contesto: 'menu' }))).toBe('menu')
    // il contesto dichiarato vince su quello del gruppo
    expect(contestoDi(voce({ gruppo: 'riproduzione', tasti: ['↓'], azione: 'volume-giu', contesto: 'menu' }))).toBe('menu')
  })

  it('il lettore sta con tutti; editor e soundboard sono pagine diverse e non sono mai aperti insieme', () => {
    expect(attiviInsieme('lettore', 'editor')).toBe(true)
    expect(attiviInsieme('lettore', 'soundboard')).toBe(true)
    expect(attiviInsieme('editor', 'editor')).toBe(true)
    expect(attiviInsieme('editor', 'soundboard')).toBe(false)
    expect(attiviInsieme('soundboard', 'editor')).toBe(false)
  })

  it('un menu si apre sopra qualunque pagina', () => {
    for (const c of ['lettore', 'editor', 'soundboard', 'menu'] as const) expect(attiviInsieme('menu', c)).toBe(true)
  })

  it("App.tsx lo garantisce: la soundboard riceve i tasti solo se l'editor è chiuso", () => {
    expect(app).toMatch(/const paginaSoundboard = !editor && corrente\.tipo === 'soundboard'/)
  })
})

describe('un menu con il fuoco prende i suoi tasti', () => {
  it("App.tsx lo garantisce: i tasti dell'editor vengono prima di quelli del lettore (Mod+S salva, non gira lo shuffle)", () => {
    const editor = app.indexOf('tastiEditor.current?.(e)')
    expect(editor).toBeGreaterThan(-1)
    expect(editor).toBeLessThan(app.indexOf('shortcutFor({'))
  })

  it("App.tsx lo garantisce: con il fuoco in un menu i tasti dell'app non scattano", () => {
    expect(app).toMatch(/if \(inUnMenu\(e\)\) return/)
  })

  it('i tasti di un menu non si scontrano con quelli delle pagine: il menu vince', () => {
    const voci = [
      voce({ tasti: ['↓'], azione: 'volume-giu' }),
      voce({ gruppo: 'elenchi', tasti: ['↓'], contesto: 'menu', descrizione: 'giù nel menu' }),
      voce({ gruppo: 'soundboard', tasti: ['Esc'], id: 'sfuma-soundboard' }),
      voce({ gruppo: 'elenchi', tasti: ['Esc'], contesto: 'menu', descrizione: 'chiude il menu' }),
    ]
    expect(trovaCollisioni(voci, [])).toEqual([])
  })

  it('due cose diverse sullo stesso tasto dentro un menu sono ancora una collisione', () => {
    const voci = [
      voce({ gruppo: 'elenchi', tasti: ['Invio'], contesto: 'menu', descrizione: 'attiva' }),
      voce({ gruppo: 'elenchi', tasti: ['Invio'], contesto: 'menu', descrizione: 'chiude' }),
    ]
    expect(trovaCollisioni(voci, [])).toEqual([
      { tasto: 'invio', contesti: ['menu', 'menu'], fanno: ['attiva', 'chiude'] },
    ])
  })

  it("nell'elenco unico Esc chiude il menu aperto e, fuori da un menu, sfuma i suoni", () => {
    const esc = SCORCIATOIE.filter((v) => v.tasti.includes('Esc'))
    expect(esc.map(contestoDi).sort()).toEqual(['menu', 'soundboard'])
  })
})

describe('normalizzaTasto', () => {
  it('Mod è Ctrl fuori dal Mac e Cmd sul Mac', () => {
    expect(normalizzaTasto('Mod+Z', 'altro')).toBe('ctrl+z')
    expect(normalizzaTasto('Mod+Z', 'mac')).toBe('cmd+z')
    expect(normalizzaTasto('Ctrl+Z', 'mac')).toBe('ctrl+z')
  })

  it('i modificatori stanno in un ordine fisso, qualunque sia quello scritto', () => {
    expect(normalizzaTasto('Maiusc+Alt+X', 'altro')).toBe('alt+maiusc+x')
    expect(normalizzaTasto('Alt+Maiusc+X', 'altro')).toBe('alt+maiusc+x')
    expect(normalizzaTasto('Maiusc+Mod+Z', 'altro')).toBe('ctrl+maiusc+z')
  })

  it('un tasto solo resta com\'è, in minuscolo', () => {
    expect(normalizzaTasto('Esc', 'mac')).toBe('esc')
    expect(normalizzaTasto('?', 'altro')).toBe('?')
  })
})

describe('trovaCollisioni: scritture diverse dello stesso tasto', () => {
  it('Mod+Z e Ctrl+Z sono lo stesso tasto fuori dal Mac', () => {
    const voci = [voce({ tasti: ['Mod+Z'], azione: 'muto' }), voce({ tasti: ['Ctrl+Z'], azione: 'volume-su' })]
    expect(trovaCollisioni(voci, [])).toEqual([
      { tasto: 'ctrl+z', contesti: ['lettore', 'lettore'], fanno: ['muto', 'volume-su'] },
    ])
  })

  it('sul Mac Mod è Cmd: Mod+Z e Ctrl+Z sono tasti diversi', () => {
    const voci = [voce({ tasti: ['Mod+Z'], azione: 'muto' }), voce({ tasti: ['Ctrl+Z'], azione: 'volume-su' })]
    expect(trovaCollisioni(voci, [], ['mac'])).toEqual([])
  })

  it("l'ordine dei modificatori non conta: Alt+Maiusc+X e Maiusc+Alt+X sono lo stesso tasto", () => {
    const voci = [voce({ tasti: ['Alt+Maiusc+X'], azione: 'muto' }), voce({ tasti: ['Maiusc+Alt+X'], azione: 'volume-su' })]
    expect(trovaCollisioni(voci, [])).toHaveLength(1) // uguale nei due sistemi: una volta sola
    expect(trovaCollisioni(voci, [], ['mac'])).toEqual([
      { tasto: 'alt+maiusc+x', contesti: ['lettore', 'lettore'], fanno: ['muto', 'volume-su'] },
    ])
  })
})

describe('trovaCollisioni', () => {
  it('due azioni sullo stesso tasto nello stesso contesto sono una collisione', () => {
    const voci = [voce({ tasti: ['X'], azione: 'muto' }), voce({ tasti: ['X'], azione: 'volume-su' })]
    expect(trovaCollisioni(voci, [])).toEqual([
      { tasto: 'x', contesti: ['lettore', 'lettore'], fanno: ['muto', 'volume-su'] },
    ])
  })

  it("lo stesso tasto è due cose solo se i brani si somigliano: adaptive e non adaptive non si pestano", () => {
    const adaptive = voce({ tasti: ['Maiusc+→'], azione: 'sezione-successiva', adaptive: true })
    const fuori = voce({ tasti: ['Maiusc+→'], azione: 'salto-avanti', adaptive: false })
    expect(trovaCollisioni([adaptive, fuori], [])).toEqual([])
    // una voce senza vincolo vale sempre, quindi si scontra con entrambe
    const sempre = voce({ tasti: ['Maiusc+→'], azione: 'muto' })
    expect(trovaCollisioni([sempre, fuori], [])).toHaveLength(1)
    expect(trovaCollisioni([sempre, adaptive], [])).toHaveLength(1)
  })

  it('lo stesso tasto per la stessa cosa non è una collisione (Canc nei marcatori e nelle sezioni)', () => {
    const voci = [
      voce({ gruppo: 'editor-marcatori', tasti: ['Canc'], comando: 'elimina-sezione' }),
      voce({ gruppo: 'editor-sezioni', tasti: ['Canc', 'Backspace'], comando: 'elimina-sezione' }),
    ]
    expect(trovaCollisioni(voci, [])).toEqual([])
  })

  it('un tasto del lettore dato a un riquadro della soundboard è una collisione', () => {
    const voci = [voce({ tasti: ['S'], azione: 'sezione-successiva' })]
    expect(trovaCollisioni(voci, ['a', 's'])).toHaveLength(1)
    expect(trovaCollisioni(voci, ['a', 'd'])).toEqual([])
  })

  it("un tasto dell'editor uguale a un riquadro non conta: le due pagine non sono mai aperte insieme", () => {
    const voci = [voce({ gruppo: 'editor-marcatori', tasti: ['T'], comando: 'tap-tempo' })]
    expect(trovaCollisioni(voci, ['t'])).toEqual([])
  })

  it('gesti e combinazioni con Mod o Alt non si scontrano coi tasti nudi', () => {
    const voci = [
      voce({ tasti: ['Clic'], descrizione: 'a' }),
      voce({ tasti: ['Clic'], descrizione: 'b' }),
      voce({ gruppo: 'editor-modifica', tasti: ['Mod+S'], comando: 'salva' }),
      voce({ tasti: ['S'], azione: 'sezione-successiva' }),
    ]
    expect(trovaCollisioni(voci, [])).toEqual([])
  })
})

describe('i tasti della soundboard', () => {
  it('Mod+Z, Mod+Maiusc+Z e Mod+S sono anche dell\'editor, ma le due pagine non sono mai aperte insieme', () => {
    const voci = SCORCIATOIE.filter(
      (v) => ['Mod+Z', 'Mod+Maiusc+Z', 'Mod+S'].includes(v.tasti[0]) && contestoDi(v) !== 'lettore',
    )
    expect(new Set(voci.map(contestoDi))).toEqual(new Set(['editor', 'soundboard']))
    expect(trovaCollisioni(voci, [])).toEqual([])
  })

  it('Mod+E e la lettera E non collidono: E resta il tasto di un riquadro', () => {
    expect(TASTI_RIQUADRI).toContain('e')
    expect(SCORCIATOIE.some((v) => v.tasti.includes('Mod+E'))).toBe(true)
    expect(trovaCollisioni(SCORCIATOIE, TASTI_RIQUADRI).filter((c) => c.tasto.endsWith('e'))).toEqual([])
  })

  it('Mod+Maiusc+E (sezioni degli elenchi, del lettore) è un tasto diverso da Mod+E della soundboard', () => {
    const sezioni = SCORCIATOIE.find((v) => v.azione === 'sezioni-elenchi')
    expect(sezioni?.tasti).toEqual(['Mod+Maiusc+E'])
    expect(contestoDi(sezioni!)).toBe('lettore')
    for (const sistema of ['mac', 'altro'] as const) {
      expect(normalizzaTasto('Mod+Maiusc+E', sistema)).not.toBe(normalizzaTasto('Mod+E', sistema))
    }
    expect(trovaCollisioni(SCORCIATOIE, TASTI_RIQUADRI)).toEqual([])
  })

  it('una voce della soundboard è nel contesto soundboard, anche con un gruppo di altro tipo', () => {
    expect(contestoDi(voce({ tasti: ['Mod+D'], soundboard: 'duplica-suono' }))).toBe('soundboard')
  })

  it('due azioni della soundboard sullo stesso tasto sono ancora una collisione', () => {
    const doppia = voce({ gruppo: 'soundboard', tasti: ['Mod+D'], descrizione: 'un\'altra cosa', soundboard: 'elimina-suono' })
    const trovate = trovaCollisioni([...SCORCIATOIE, doppia], TASTI_RIQUADRI)
    expect(trovate).toEqual([
      { tasto: 'cmd+d', contesti: ['soundboard', 'soundboard'], fanno: ['duplica-suono', 'elimina-suono'] },
      { tasto: 'ctrl+d', contesti: ['soundboard', 'soundboard'], fanno: ['duplica-suono', 'elimina-suono'] },
    ])
  })

  it('un tasto del lettore dato a una voce della soundboard è una collisione (M è il muto)', () => {
    const muto = voce({ gruppo: 'soundboard', tasti: ['M'], soundboard: 'rinomina-suono' })
    const trovate = trovaCollisioni([...SCORCIATOIE, muto], TASTI_RIQUADRI)
    expect(trovate).toEqual([{ tasto: 'm', contesti: ['lettore', 'soundboard'], fanno: ['muto', 'rinomina-suono'] }])
  })

  it('un tasto della soundboard uguale a uno dei riquadri è una collisione', () => {
    const lettera = voce({ gruppo: 'soundboard', tasti: ['Q'], soundboard: 'rinomina-suono' })
    expect(trovaCollisioni([lettera], TASTI_RIQUADRI)).toEqual([
      { tasto: 'q', contesti: ['soundboard', 'soundboard'], fanno: ['rinomina-suono', 'riquadro q'] },
    ])
  })
})

describe("l'elenco unico delle scorciatoie", () => {
  it('nessun tasto fa due cose in contesti attivi insieme, riquadri della soundboard compresi', () => {
    expect(trovaCollisioni(SCORCIATOIE, TASTI_RIQUADRI)).toEqual([])
  })

  it('una voce in più sullo stesso tasto verrebbe trovata (mutazione)', () => {
    const doppia = voce({ tasti: ['M'], azione: 'volume-su' })
    expect(trovaCollisioni([...SCORCIATOIE, doppia], TASTI_RIQUADRI).map((c) => c.tasto)).toContain('m')
  })

  it('i tasti singoli del lettore sono M, N, S, e i riquadri non li prendono', () => {
    expect([...tastiDelLettore()].sort()).toEqual(['m', 'n', 's'])
    for (const t of tastiDelLettore()) expect(TASTI_RIQUADRI).not.toContain(t)
  })
})
