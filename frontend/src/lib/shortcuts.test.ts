import { describe, expect, it } from 'vitest'
import { PASSO_SALTO_S, posizioneDopoSalto, shortcutFor, tastoDelRadio } from './shortcuts'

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

  it('Maiusc+Mod+frecce: sezione dopo o prima subito; Mod da solo resta il brano', () => {
    for (const mod of [{ meta: true }, { ctrl: true }]) {
      expect(key('ArrowRight', { ...mod, shift: true })).toBe('sezione-successiva-subito')
      expect(key('ArrowLeft', { ...mod, shift: true })).toBe('sezione-precedente-subito')
      expect(key('ArrowRight', mod)).toBe('brano-successivo')
    }
  })

  it('spazio è sempre play/pausa, come nelle DAW, anche con un pulsante selezionato', () => {
    expect(key(' ')).toBe('play-pausa')
  })

  it('non interferisce con la scrittura nei campi di testo', () => {
    expect(key(' ', { scrivendo: true })).toBeNull()
    expect(key('m', { scrivendo: true })).toBeNull()
    expect(key('n', { scrivendo: true })).toBeNull()
  })

  it('Mod+Maiusc+E mostra o nasconde le sezioni degli elenchi; Mod+E e la E da sole no', () => {
    expect(key('E', { meta: true, shift: true })).toBe('sezioni-elenchi')
    expect(key('E', { ctrl: true, shift: true })).toBe('sezioni-elenchi')
    expect(key('e', { meta: true })).toBeNull()
    expect(key('e')).toBeNull()
    expect(key('E', { meta: true, shift: true, alt: true })).toBeNull()
    expect(key('E', { meta: true, shift: true, scrivendo: true })).toBeNull()
  })

  it('lascia stare le combinazioni con i tasti modificatori e i tasti sconosciuti', () => {
    expect(key('q', { meta: true })).toBeNull()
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

  it('T è il tap tempo, con o senza maiuscole, ma non scrivendo né con altri tasti premuti', () => {
    expect(tasto('t')).toBe('tap-tempo')
    expect(tasto('T')).toBe('tap-tempo')
    expect(tasto('t', { scrivendo: true })).toBeNull()
    expect(tasto('t', { meta: true })).toBeNull()
    expect(tasto('t', { ctrl: true })).toBeNull()
    expect(tasto('t', { alt: true })).toBeNull()
  })

  it('frecce di lato senza Alt restano il cambio di sezione del lettore', () => {
    expect(tasto('ArrowLeft')).toBeNull()
    expect(tasto('ArrowRight')).toBeNull()
    expect(tasto('ArrowLeft', { shift: true })).toBeNull()
    expect(tasto('ArrowRight', { shift: true })).toBeNull()
  })

  it('Spazio è play/pausa del brano dell\'editor, con o senza Maiuscolo, non scrivendo e senza altri modificatori', () => {
    expect(tasto(' ')).toBe('play-pausa')
    // Maiuscolo+Spazio non deve cadere sul lettore: nell'editor suona il brano dell'editor
    expect(tasto(' ', { shift: true })).toBe('play-pausa')
    expect(tasto(' ', { scrivendo: true })).toBeNull()
    expect(tasto(' ', { ctrl: true })).toBeNull()
    expect(tasto(' ', { meta: true })).toBeNull()
    expect(tasto(' ', { alt: true })).toBeNull()
    expect(tasto(' ', { scrivendo: true, shift: true })).toBeNull()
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
})

describe('tastoDelRadio', () => {
  const radio = { tag: 'INPUT', type: 'radio' }

  it('con un radio a fuoco frecce e Spazio sono suoi: muovono la scelta', () => {
    for (const k of ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', ' ']) expect(tastoDelRadio(radio, k)).toBe(true)
  })

  it("gli altri tasti restano all'app, anche sul radio", () => {
    for (const k of ['m', 'n', 's', 'Escape', 'Delete', 'Enter']) expect(tastoDelRadio(radio, k)).toBe(false)
  })

  it('su tutto ciò che non è un radio nessun tasto è suo', () => {
    expect(tastoDelRadio({ tag: 'BUTTON', type: 'button' }, ' ')).toBe(false)
    expect(tastoDelRadio({ tag: 'INPUT', type: 'checkbox' }, 'ArrowLeft')).toBe(false)
    expect(tastoDelRadio({ tag: 'DIV', type: '' }, 'ArrowUp')).toBe(false)
  })
})

describe('scorciatoie standard, come Spotify desktop', () => {
  /** Mod è Cmd su Mac e Ctrl altrove: ogni prova vale per tutti e due. */
  const conMod = (k: string, extra: Partial<Parameters<typeof shortcutFor>[0]> = {}) => [
    key(k, { meta: true, ...extra }),
    key(k, { ctrl: true, ...extra }),
  ]

  it('Mod+F e Mod+L portano alla ricerca', () => {
    expect(conMod('f')).toEqual(['cerca', 'cerca'])
    expect(conMod('l')).toEqual(['cerca', 'cerca'])
    expect(conMod('F')).toEqual(['cerca', 'cerca'])
  })

  it('Mod+→ e Mod+← sono brano dopo e brano prima', () => {
    expect(conMod('ArrowRight')).toEqual(['brano-successivo', 'brano-successivo'])
    expect(conMod('ArrowLeft')).toEqual(['brano-precedente', 'brano-precedente'])
  })

  it('Mod+↑ e Mod+↓ sono il volume, come le frecce semplici', () => {
    expect(conMod('ArrowUp')).toEqual(['volume-su', 'volume-su'])
    expect(conMod('ArrowDown')).toEqual(['volume-giu', 'volume-giu'])
  })

  it('Mod+R gira la ripetizione', () => {
    expect(conMod('r')).toEqual(['ripetizione', 'ripetizione'])
  })

  it("Maiusc+→ e Maiusc+← saltano di 5 secondi fuori dall'adaptive", () => {
    expect(key('ArrowRight', { shift: true, adaptive: false })).toBe('salto-avanti')
    expect(key('ArrowLeft', { shift: true, adaptive: false })).toBe('salto-indietro')
  })

  it('in adaptive Maiusc+frecce cambiano ancora sezione, e le frecce semplici non cambiano mai', () => {
    for (const adaptive of [true, false, undefined]) {
      expect(key('ArrowRight', { adaptive })).toBe('sezione-successiva-fine')
      expect(key('ArrowLeft', { adaptive })).toBe('sezione-precedente-fine')
      expect(key('ArrowUp', { adaptive })).toBe('volume-su')
      expect(key('ArrowDown', { adaptive })).toBe('volume-giu')
    }
    expect(key('ArrowRight', { shift: true, adaptive: true })).toBe('sezione-successiva')
    expect(key('ArrowLeft', { shift: true, adaptive: true })).toBe('sezione-precedente')
    expect(key('ArrowRight', { shift: true })).toBe('sezione-successiva')
  })

  it("con Maiusc le altre lettere restano quelle di prima, anche fuori dall'adaptive", () => {
    expect(key('m', { shift: true, adaptive: false })).toBe('muto')
    expect(key('ArrowUp', { shift: true, adaptive: false })).toBe('volume-su')
  })

  it('niente scatta scrivendo in un campo di testo', () => {
    for (const k of ['f', 'l', 'r', 'ArrowRight', 'ArrowLeft', 'ArrowUp', 'ArrowDown']) {
      expect(conMod(k, { scrivendo: true }), `Mod+${k}`).toEqual([null, null])
    }
    expect(key('ArrowRight', { shift: true, adaptive: false, scrivendo: true })).toBeNull()
  })

  it('Mod+Maiusc, Mod+Alt e Cmd+Ctrl insieme non sono scorciatoie del lettore', () => {
    expect(conMod('f', { shift: true })).toEqual([null, null])
    expect(conMod('r', { alt: true })).toEqual([null, null])
    expect(key('ArrowRight', { meta: true, ctrl: true })).toBeNull()
  })

  it('Mod+S gira lo shuffle del lettore (nell\'editor salva: ci pensa l\'editor, che ha la precedenza)', () => {
    expect(conMod('s')).toEqual(['shuffle', 'shuffle'])
    expect(conMod('S')).toEqual(['shuffle', 'shuffle'])
  })

  it('Mod+S scrivendo, con Alt o con Maiusc non gira lo shuffle', () => {
    expect(conMod('s', { scrivendo: true })).toEqual([null, null])
    expect(conMod('s', { alt: true })).toEqual([null, null])
    expect(conMod('s', { shift: true })).toEqual([null, null])
  })

  it('la S da sola resta la sezione successiva', () => {
    expect(key('s')).toBe('sezione-successiva')
  })
})

describe('posizioneDopoSalto', () => {
  it('avanti e indietro di 5 secondi', () => {
    expect(posizioneDopoSalto(30, PASSO_SALTO_S, 200)).toBe(35)
    expect(posizioneDopoSalto(30, -PASSO_SALTO_S, 200)).toBe(25)
  })

  it("non esce dal brano: né prima dell'inizio né oltre la fine", () => {
    expect(posizioneDopoSalto(2, -5, 200)).toBe(0)
    expect(posizioneDopoSalto(198, 5, 200)).toBe(200)
  })
})
