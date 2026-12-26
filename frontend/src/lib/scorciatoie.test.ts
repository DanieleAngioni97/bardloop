import { describe, expect, it } from 'vitest'
import app from '../App.tsx?raw'
import {
  chiaveDa,
  eGesto,
  etichettaTasto,
  filtraScorciatoie,
  GRUPPI_SCORCIATOIE,
  SCORCIATOIE,
  sistemaDa,
  tastiDi,
  titoloConTasto,
  type IdScorciatoia,
  type Sistema,
  type VoceScorciatoia,
} from './scorciatoie'
import { voceDopoTasto } from './menu'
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

const conGesto = (combinazione: string) => combinazione.split('+').some(eGesto)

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
          if (v.azione) expect(shortcutFor({ ...e, adaptive: v.adaptive }), `${c}: ${v.descrizione}`).toBe(v.azione)
          if (v.comando) expect(comandoEditor(e), `${c}: ${v.descrizione}`).toBe(v.comando)
        }
      }
    }
  })

  it('ogni azione del lettore e ogni comando dell\'editor sta nell\'elenco', () => {
    for (const a of AZIONI_LETTORE) expect(SCORCIATOIE.some((v) => v.azione === a), a).toBe(true)
    for (const c of COMANDI_EDITOR) expect(SCORCIATOIE.some((v) => v.comando === c), c).toBe(true)
  })

  it('App.tsx esegue ogni azione del lettore', () => {
    for (const a of AZIONI_LETTORE) expect(app, a).toContain(`scorciatoia === '${a}'`)
  })

  it('usa solo tasti e gesti che l\'interfaccia sa mostrare', () => {
    for (const v of SCORCIATOIE) {
      expect(v.tasti.length, v.descrizione).toBeGreaterThan(0)
      for (const c of v.tasti) {
        for (const t of c.split('+')) {
          const noto =
            eGesto(t) || ['Mod', 'Ctrl', 'Alt', 'Maiusc', 'Tasto del riquadro'].includes(t) || chiaveDa(t) !== null
          expect(noto, `«${t}» in «${c}»`).toBe(true)
        }
      }
    }
  })

  it('una voce con tasti da tastiera dice quale comando fa partire, tranne Esc, i riquadri e i menu', () => {
    const senza = SCORCIATOIE.filter(
      (v) => !v.azione && !v.comando && !v.soundboard && !v.contesto && v.tasti.some((c) => !conGesto(c)),
    )
    expect(senza.map((v) => v.tasti[0]).sort()).toEqual(['Esc', 'Maiusc+Esc', 'Tasto del riquadro'].sort())
  })

  it('i tasti di un menu aperto muovono davvero il fuoco, come in MenuAzioni (voceDopoTasto)', () => {
    const muovono = SCORCIATOIE.filter((v) => v.contesto === 'menu')
      .flatMap((v) => v.tasti)
      .filter((t) => ['↑', '↓', 'Home', 'Fine'].includes(t))
    expect(muovono.sort()).toEqual(['Fine', 'Home', '↑', '↓'])
    for (const t of muovono) expect(voceDopoTasto(chiaveDa(t)!, 1, [true, true, true]), t).not.toBeNull()
  })
})

describe('SCORCIATOIE: nessun tasto fa due cose nello stesso contesto', () => {
  /** Le voci di un contesto, con i tasti da tastiera (senza gesti) e cosa fanno. */
  const voci = (contesto: 'azione' | 'comando') =>
    SCORCIATOIE.flatMap((v) =>
      v[contesto]
        ? v.tasti
            .filter((t) => !conGesto(t))
            // un tasto per l'adaptive e uno per gli altri brani sono due tasti distinti
            .map((t) => ({ tasto: v.adaptive === undefined ? t : `${t} (adaptive: ${v.adaptive})`, fa: v[contesto]!, descrizione: v.descrizione }))
        : [],
    )
  const perTasto = (elenco: ReturnType<typeof voci>) => {
    const mappa = new Map<string, Set<string>>()
    for (const { tasto, fa } of elenco) mappa.set(tasto, (mappa.get(tasto) ?? new Set()).add(fa))
    return mappa
  }

  it('lettore: ogni tasto ha una sola azione', () => {
    for (const [tasto, azioni] of perTasto(voci('azione'))) expect([...azioni], `lettore, tasto ${tasto}`).toHaveLength(1)
  })

  it('editor: ogni tasto ha un solo comando', () => {
    for (const [tasto, comandi] of perTasto(voci('comando'))) expect([...comandi], `editor, tasto ${tasto}`).toHaveLength(1)
  })

  it('i tasti dell\'editor passano davanti a quelli del lettore: solo N e Mod+S (salva, non shuffle) lo fanno di proposito', () => {
    const lettore = perTasto(voci('azione'))
    const sovrapposti = [...perTasto(voci('comando'))]
      .filter(([tasto, comandi]) => {
        const azioni = lettore.get(tasto)
        return azioni !== undefined && ![...comandi].every((c) => azioni.has(c))
      })
      .map(([tasto]) => tasto)
    expect(sovrapposti).toEqual(['N', 'Mod+S'])
  })
})

describe('SCORCIATOIE: come Spotify desktop', () => {
  it('ricerca, brano dopo e prima, ripetizione e salto, scritti per il sistema in uso', () => {
    expect(tastiDi('cerca', 'mac')).toBe('Cmd+F')
    expect(tastiDi('cerca', 'altro')).toBe('Ctrl+F')
    expect(tastiDi('brano-precedente', 'mac')).toBe('Cmd+←')
    expect(tastiDi('ripetizione', 'altro')).toBe('Ctrl+R')
  })

  it('lo shuffle è Mod+S, scritto per il sistema in uso, e l\'editor tiene per sé Mod+S come «salva»', () => {
    expect(tastiDi('shuffle', 'mac')).toBe('Cmd+S')
    expect(tastiDi('shuffle', 'altro')).toBe('Ctrl+S')
    expect(tastiDi('salva', 'mac')).toBe('Cmd+S')
    expect(SCORCIATOIE.find((v) => v.azione === 'shuffle')?.descrizione).toMatch(/casual/i)
  })

  it('Mod+F e Mod+L sono due modi della stessa voce, nell\'elenco delle Impostazioni', () => {
    expect(SCORCIATOIE.find((v) => v.azione === 'cerca')?.tasti).toEqual(['Mod+F', 'Mod+L'])
  })

  it('il volume e il brano dopo tengono i tasti di prima e aggiungono quelli con Mod', () => {
    expect(SCORCIATOIE.find((v) => v.azione === 'volume-su')?.tasti).toEqual(['↑', 'Mod+↑'])
    expect(SCORCIATOIE.find((v) => v.azione === 'volume-giu')?.tasti).toEqual(['↓', 'Mod+↓'])
    expect(SCORCIATOIE.find((v) => v.azione === 'brano-successivo')?.tasti).toEqual(['N', 'Mod+→'])
  })

  it("nell'editor Mod+frecce, Mod+F, Mod+L e Mod+R non sono comandi: restano al lettore", () => {
    for (const sistema of SISTEMI) {
      for (const k of ['ArrowRight', 'ArrowLeft', 'ArrowUp', 'ArrowDown', 'f', 'l', 'r']) {
        const e = { key: k, scrivendo: false, ctrl: sistema === 'altro', meta: sistema === 'mac', alt: false, shift: false }
        expect(comandoEditor(e), `Mod+${k}`).toBeNull()
      }
    }
  })
})

describe('SCORCIATOIE: il contenuto vero', () => {
  it('il tap tempo è il tasto T, nel gruppo dei marcatori di tempo', () => {
    const voce = SCORCIATOIE.find((v) => v.comando === 'tap-tempo')
    expect(voce?.tasti).toEqual(['T'])
    expect(voce?.gruppo).toBe('editor-marcatori')
    expect(voce?.descrizione).toMatch(/tap|BPM/i)
    expect(tastiDi('tap-tempo', 'mac')).toBe('T')
  })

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

  it('la soundboard: Esc, Mod+E e «?» ovunque; i riquadri in Suona; selezione, duplica, elimina e annulla in Modifica', () => {
    const di = (momento: string) => SCORCIATOIE.filter((v) => v.gruppo === 'soundboard' && v.momento === momento).map((v) => v.tasti[0])
    expect(di('ovunque')).toEqual(['Esc', 'Maiusc+Esc', 'Mod+E', '?'])
    expect(di('suona')).toEqual(['Tasto del riquadro', 'Clic', 'Clic destro'])
    expect(di('modifica')).toEqual([
      'Clic',
      'Doppio clic',
      'Trascina',
      'Alt+Trascina',
      'Alt+←',
      'Alt+Maiusc+←',
      'Mod+D',
      'Canc',
      'Mod+Z',
      'Mod+Maiusc+Z',
    ])
  })

  it('i tasti della soundboard si cercano per nome e si scrivono per il sistema; il tasto vince sul gesto', () => {
    expect(tastiDi('passa-momento', 'mac')).toBe('Cmd+E')
    expect(tastiDi('duplica-suono', 'altro')).toBe('Ctrl+D')
    expect(tastiDi('rinomina-suono', 'mac')).toBe('Invio')
    expect(tastiDi('apri-tasti', 'altro')).toBe('?')
    expect(tastiDi('sposta-suono', 'mac')).toBe('Option+Maiusc+←')
    expect(titoloConTasto('Passa a Modifica', 'passa-momento', 'altro')).toBe('Passa a Modifica (Ctrl+E)')
  })
})

describe("SCORCIATOIE: le funzioni già nell'interfaccia", () => {
  it("lo zoom dell'onda: Mod+rotella o pizzico sul trackpad", () => {
    const zoom = SCORCIATOIE.find((v) => v.gruppo === 'editor-onda' && v.tasti.includes('Mod+Rotella'))
    expect(zoom?.tasti).toEqual(['Mod+Rotella', 'Pizzica'])
    expect(zoom?.descrizione).toMatch(/zoom/i)
    expect(eGesto('Rotella')).toBe(true)
    expect(eGesto('Pizzica')).toBe(true)
  })

  it('il segnaposto di una sezione: il doppio clic suona da lì, il clic destro rinomina', () => {
    const gesto = (tasto: string) => SCORCIATOIE.find((v) => v.gruppo === 'editor-sezioni' && v.tasti.includes(tasto))
    expect(gesto('Doppio clic')?.descrizione).toMatch(/suona dall'inizio/)
    expect(gesto('Clic destro')?.descrizione).toMatch(/Rinomina/)
    expect(SCORCIATOIE.some((v) => v.gruppo === 'editor-sezioni' && /Sul nome di una sezione/.test(v.descrizione))).toBe(false)
  })

  it("il clic destro sull'onda apre il menu delle azioni", () => {
    const destro = SCORCIATOIE.find((v) => v.gruppo === 'editor-onda' && v.tasti.includes('Clic destro'))
    expect(destro?.descrizione).toMatch(/menu/)
  })

  it('un menu aperto: frecce su e giù, Home, Fine, Invio, Spazio ed Esc, tutti nel contesto «menu»', () => {
    const tasti = SCORCIATOIE.filter((v) => v.contesto === 'menu').flatMap((v) => v.tasti)
    for (const t of ['↑', '↓', 'Home', 'Fine', 'Invio', 'Spazio', 'Esc']) expect(tasti, t).toContain(t)
  })

  it('un menu con sottomenu: → lo apre, ← lo chiude, tutti e due nel contesto «menu»', () => {
    const apre = SCORCIATOIE.find((v) => v.contesto === 'menu' && v.tasti.includes('→'))
    const chiude = SCORCIATOIE.find((v) => v.contesto === 'menu' && v.tasti.includes('←'))
    expect(apre?.descrizione).toMatch(/sottomenu/)
    expect(chiude?.descrizione).toMatch(/sottomenu/)
  })

  it('Home e Fine sono tasti noti', () => {
    expect(chiaveDa('Home')).toBe('Home')
    expect(chiaveDa('Fine')).toBe('End')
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

describe('titoloConTasto', () => {
  it('scrive il tasto dell\'elenco tra parentesi, col nome giusto per il sistema', () => {
    expect(titoloConTasto('Salva la scheda', 'salva', 'mac')).toBe('Salva la scheda (Cmd+S)')
    expect(titoloConTasto('Salva la scheda', 'salva', 'altro')).toBe('Salva la scheda (Ctrl+S)')
    expect(titoloConTasto('Play', 'play-pausa', 'mac')).toBe('Play (Spazio)')
    expect(titoloConTasto('Muto', 'muto', 'altro')).toBe('Muto (M)')
    expect(titoloConTasto('Brano successivo', 'brano-successivo', 'mac')).toBe('Brano successivo (N)')
    expect(titoloConTasto('Nuova sezione', 'nuova-sezione', 'altro')).toBe('Nuova sezione (N)')
    expect(titoloConTasto('Sfuma tutto', 'sfuma-soundboard', 'mac')).toBe('Sfuma tutto (Esc)')
    expect(titoloConTasto('Ferma subito', 'ferma-soundboard', 'mac')).toBe('Ferma subito (Maiusc+Esc)')
    expect(titoloConTasto('Cursore alla battuta prima', 'cursore-indietro', 'mac')).toBe('Cursore alla battuta prima (Option+←)')
    expect(titoloConTasto('Cursore alla battuta prima', 'cursore-indietro', 'altro')).toBe('Cursore alla battuta prima (Alt+←)')
    expect(titoloConTasto('Ripeti', 'ripeti', 'mac')).toBe('Ripeti (Cmd+Maiusc+Z)')
  })

  it('le sezioni degli elenchi: Mod+Maiusc+E, Cmd sul Mac e Ctrl altrove, nel gruppo degli elenchi', () => {
    expect(titoloConTasto('Mostra le sezioni', 'sezioni-elenchi', 'mac')).toBe('Mostra le sezioni (Cmd+Maiusc+E)')
    expect(titoloConTasto('Mostra le sezioni', 'sezioni-elenchi', 'altro')).toBe('Mostra le sezioni (Ctrl+Maiusc+E)')
    expect(SCORCIATOIE.find((v) => v.azione === 'sezioni-elenchi')?.gruppo).toBe('elenchi')
  })

  it('ogni azione del lettore e ogni comando dell\'editor ha un tasto da mostrare', () => {
    const ids: IdScorciatoia[] = [...AZIONI_LETTORE, ...COMANDI_EDITOR, 'sfuma-soundboard', 'ferma-soundboard']
    for (const id of ids) {
      for (const sistema of SISTEMI) expect(titoloConTasto('X', id, sistema), id).toMatch(/^X \(.+\)$/)
    }
  })
})
