/** Tutte le scorciatoie dell'app, in un posto solo: la pagina Impostazioni le mostra, i tasti
 * del lettore (shortcuts.ts) ne ricavano la tabella, e un test confronta ogni voce con i gestori
 * di tastiera veri (scorciatoie.test.ts), così l'elenco e il codice non divergono. */

import type { ComandoEditor, Scorciatoia } from './shortcuts'
import type { AzioneSoundboard } from './tasti-soundboard'

export type Sistema = 'mac' | 'altro'

export const GRUPPI_SCORCIATOIE = [
  { id: 'riproduzione', titolo: 'Riproduzione' },
  { id: 'navigazione', titolo: 'Navigazione' },
  { id: 'elenchi', titolo: 'Elenchi e menu' },
  { id: 'soundboard', titolo: 'Soundboard' },
  { id: 'editor-onda', titolo: 'Editor: onda e cursore' },
  { id: 'editor-marcatori', titolo: 'Editor: marcatori di tempo e griglia' },
  { id: 'editor-tratti', titolo: 'Editor: tratti e analisi' },
  { id: 'editor-sezioni', titolo: 'Editor: sezioni' },
  { id: 'editor-modifica', titolo: 'Editor: annulla, ripeti e salva' },
] as const

export type IdGruppo = (typeof GRUPPI_SCORCIATOIE)[number]['id']

/** Il gruppo su cui si apre la pagina dall'editor della scheda. */
export const GRUPPO_EDITOR: IdGruppo = 'editor-onda'

/** Dove vale una voce, per il controllo delle collisioni (collisioni-scorciatoie.ts). */
export type ContestoVoce = 'lettore' | 'editor' | 'soundboard' | 'menu'

export type VoceScorciatoia = {
  gruppo: IdGruppo
  /**
   * Modi equivalenti di fare la stessa cosa. Ogni modo è una combinazione scritta con «+»:
   * `Mod` è Cmd su Mac e Ctrl altrove, `Alt` è Option su Mac, `Maiusc` il tasto delle maiuscole;
   * `Clic`, `Doppio clic`, `Trascina`… sono gesti del mouse o del trackpad, non tasti.
   */
  tasti: string[]
  descrizione: string
  /** Il lettore (shortcutFor): se c'è, il test controlla che ogni tasto faccia questa azione */
  azione?: Scorciatoia
  /**
   * Il tipo di brano per cui vale la voce: `true` solo in adaptive, `false` solo fuori dall'adaptive
   * (`Tasto.adaptive` in shortcuts.ts). Assente: sempre. Due voci con lo stesso tasto possono
   * stare insieme solo se una vale in adaptive e l'altra no.
   */
  adaptive?: boolean
  /** L'editor della scheda (comandoEditor): idem */
  comando?: ComandoEditor
  /** Un nome per i tasti che non fanno né un'azione né un comando, per cercarli (`tastiDi`) */
  id?: 'sfuma-soundboard' | 'ferma-soundboard'
  /** La soundboard (gestoreTastiSoundboard): idem */
  soundboard?: AzioneSoundboard
  /** Per le voci della soundboard: quando valgono, per il pannello dei tasti */
  momento?: 'ovunque' | 'suona' | 'modifica'
  /** Il contesto, se non si ricava dal gruppo, dall'azione o dal comando: i tasti di un menu aperto, per esempio */
  contesto?: ContestoVoce
}

/** Tutto ciò che ha una scorciatoia e si può cercare nell'elenco per nome. */
export type IdScorciatoia = ComandoEditor | Scorciatoia | AzioneSoundboard | NonNullable<VoceScorciatoia['id']>

const GESTI = ['Clic', 'Doppio clic', 'Clic destro', 'Trascina', 'Rotella', 'Pizzica', 'Swipe a destra', 'Swipe a sinistra']

export const eGesto = (token: string) => GESTI.includes(token)

export const SCORCIATOIE: VoceScorciatoia[] = [
  // lettore
  { gruppo: 'riproduzione', tasti: ['Spazio'], descrizione: 'Play / pausa', azione: 'play-pausa' },
  { gruppo: 'riproduzione', tasti: ['M'], descrizione: 'Muto sì / no', azione: 'muto' },
  { gruppo: 'riproduzione', tasti: ['↑', 'Mod+↑'], descrizione: 'Alza il volume', azione: 'volume-su' },
  { gruppo: 'riproduzione', tasti: ['↓', 'Mod+↓'], descrizione: 'Abbassa il volume', azione: 'volume-giu' },
  {
    gruppo: 'riproduzione',
    tasti: ['N', 'Mod+→'],
    descrizione: 'Passa al brano successivo (nell\'editor della scheda N crea una sezione)',
    azione: 'brano-successivo',
  },
  { gruppo: 'riproduzione', tasti: ['Mod+←'], descrizione: 'Torna al brano precedente', azione: 'brano-precedente' },
  {
    gruppo: 'riproduzione',
    tasti: ['Mod+R'],
    descrizione: 'Ripetizione: spenta, tutta la coda, il brano che suona (a ogni pressione passa alla successiva)',
    azione: 'ripetizione',
  },
  {
    gruppo: 'riproduzione',
    tasti: ['Mod+S'],
    descrizione: 'Riproduzione casuale sì / no',
    azione: 'shuffle',
  },
  {
    gruppo: 'riproduzione',
    tasti: ['S'],
    descrizione: 'Passa alla sezione successiva, al prossimo giro di battute (brano adaptive)',
    azione: 'sezione-successiva',
  },
  {
    gruppo: 'riproduzione',
    tasti: ['→'],
    descrizione: 'Sezione dopo, alla fine del giro di loop (brano adaptive)',
    azione: 'sezione-successiva-fine',
  },
  {
    gruppo: 'riproduzione',
    tasti: ['←'],
    descrizione: 'Sezione prima, alla fine del giro di loop (brano adaptive)',
    azione: 'sezione-precedente-fine',
  },
  {
    gruppo: 'riproduzione',
    tasti: ['Maiusc+→'],
    descrizione: 'Sezione dopo, al prossimo giro di battute (brano adaptive)',
    azione: 'sezione-successiva',
    adaptive: true,
  },
  {
    gruppo: 'riproduzione',
    tasti: ['Maiusc+←'],
    descrizione: 'Sezione prima, al prossimo giro di battute (brano adaptive)',
    azione: 'sezione-precedente',
    adaptive: true,
  },
  {
    gruppo: 'riproduzione',
    tasti: ['Mod+Maiusc+→'],
    descrizione: 'Sezione dopo, subito: netta o in dissolvenza come dice la scheda (brano adaptive)',
    azione: 'sezione-successiva-subito',
  },
  {
    gruppo: 'riproduzione',
    tasti: ['Mod+Maiusc+←'],
    descrizione: 'Sezione prima, subito: netta o in dissolvenza come dice la scheda (brano adaptive)',
    azione: 'sezione-precedente-subito',
  },
  {
    gruppo: 'riproduzione',
    tasti: ['Maiusc+→'],
    descrizione: 'Avanti di 5 secondi (brano non adaptive)',
    azione: 'salto-avanti',
    adaptive: false,
  },
  {
    gruppo: 'riproduzione',
    tasti: ['Maiusc+←'],
    descrizione: 'Indietro di 5 secondi (brano non adaptive)',
    azione: 'salto-indietro',
    adaptive: false,
  },

  // navigazione
  {
    gruppo: 'navigazione',
    tasti: ['Mod+F', 'Mod+L'],
    descrizione: 'Porta il cursore nella casella di ricerca, con il testo già scritto selezionato',
    azione: 'cerca',
  },
  { gruppo: 'navigazione', tasti: ['Swipe a destra'], descrizione: 'Due dita sul trackpad verso destra: torna indietro' },
  { gruppo: 'navigazione', tasti: ['Swipe a sinistra'], descrizione: 'Due dita sul trackpad verso sinistra: va avanti' },
  { gruppo: 'navigazione', tasti: ['?'], descrizione: 'Nell\'editor della scheda: apre queste scorciatoie', comando: 'aiuto' },

  // elenchi e menu
  {
    gruppo: 'elenchi',
    tasti: ['Mod+Maiusc+E'],
    descrizione: 'Mostra o nasconde le sezioni sotto i brani adaptive, in tutti gli elenchi',
    azione: 'sezioni-elenchi',
  },
  { gruppo: 'elenchi', tasti: ['Doppio clic'], descrizione: 'Su un brano dell\'elenco: lo suona' },
  { gruppo: 'elenchi', tasti: ['Clic destro'], descrizione: 'Su un brano, un album o una playlist: apre il menu delle azioni' },
  { gruppo: 'elenchi', tasti: ['Doppio clic'], descrizione: 'Sulla copertina del brano che suona, in basso: apre la sua scheda, o la crea' },
  {
    gruppo: 'elenchi',
    tasti: ['Esc'],
    descrizione: 'Chiude il menu o il pannello aperto; annulla una rinomina. Con il fuoco in un menu non sfuma i suoni',
    contesto: 'menu',
  },
  {
    gruppo: 'elenchi',
    tasti: ['↑', '↓'],
    descrizione: "In un menu aperto: sposta il fuoco sulla voce prima o dopo; dall'ultima si riparte dalla prima",
    contesto: 'menu',
  },
  { gruppo: 'elenchi', tasti: ['Home', 'Fine'], descrizione: 'In un menu aperto: prima o ultima voce', contesto: 'menu' },
  {
    gruppo: 'elenchi',
    tasti: ['→'],
    descrizione: 'Su una voce con il segno «›» (Aggiungi alla playlist): apre il sottomenu, a fuoco sulla prima scelta',
    contesto: 'menu',
  },
  {
    gruppo: 'elenchi',
    tasti: ['←'],
    descrizione: 'In un sottomenu: lo chiude e torna alla voce (Esc fa lo stesso, e chiude solo il sottomenu)',
    contesto: 'menu',
  },
  { gruppo: 'elenchi', tasti: ['Invio', 'Spazio'], descrizione: 'In un menu aperto: attiva la voce a fuoco', contesto: 'menu' },

  // soundboard: i tasti dei riquadri e Esc sono di soundboard.tsx, il resto di gestoreTastiSoundboard
  {
    gruppo: 'soundboard',
    momento: 'ovunque',
    tasti: ['Esc'],
    descrizione: 'Sfuma tutto, da qualunque pagina; prima chiude menu, pannelli e rinomina',
    id: 'sfuma-soundboard',
  },
  {
    gruppo: 'soundboard',
    momento: 'ovunque',
    tasti: ['Maiusc+Esc'],
    descrizione: 'Ferma tutto subito, da qualunque pagina',
    id: 'ferma-soundboard',
  },
  {
    gruppo: 'soundboard',
    momento: 'ovunque',
    tasti: ['Mod+E'],
    descrizione: 'Passa da Suona a Modifica e ritorno',
    soundboard: 'passa-momento',
  },
  {
    gruppo: 'soundboard',
    momento: 'ovunque',
    tasti: ['?'],
    descrizione: 'Apre e chiude l\'elenco dei tasti della soundboard',
    soundboard: 'apri-tasti',
  },
  {
    gruppo: 'soundboard',
    momento: 'suona',
    tasti: ['Tasto del riquadro'],
    descrizione: 'Il tasto del riquadro: lancia o accende il suono',
  },
  { gruppo: 'soundboard', momento: 'suona', tasti: ['Clic'], descrizione: 'Lancia o accende il suono' },
  {
    gruppo: 'soundboard',
    momento: 'suona',
    tasti: ['Clic destro'],
    descrizione: 'Modifica… apre l\'Ispettore senza uscire da Suona',
  },
  { gruppo: 'soundboard', momento: 'modifica', tasti: ['Clic'], descrizione: 'Seleziona e apre l\'Ispettore' },
  {
    gruppo: 'soundboard',
    momento: 'modifica',
    tasti: ['Doppio clic', 'Invio'],
    descrizione: 'Rinomina sul posto',
    soundboard: 'rinomina-suono',
  },
  {
    gruppo: 'soundboard',
    momento: 'modifica',
    tasti: ['Trascina'],
    descrizione: 'Su un riquadro li scambia; tra due riquadri o su una cella vuota sposta',
  },
  { gruppo: 'soundboard', momento: 'modifica', tasti: ['Alt+Trascina'], descrizione: 'Duplica' },
  {
    gruppo: 'soundboard',
    momento: 'modifica',
    tasti: ['Alt+←', 'Alt+↑', 'Alt+→', 'Alt+↓'],
    descrizione: 'Sposta la selezione',
    soundboard: 'seleziona-suono',
  },
  {
    gruppo: 'soundboard',
    momento: 'modifica',
    tasti: ['Alt+Maiusc+←', 'Alt+Maiusc+↑', 'Alt+Maiusc+→', 'Alt+Maiusc+↓'],
    descrizione: 'Sposta il suono selezionato',
    soundboard: 'sposta-suono',
  },
  {
    gruppo: 'soundboard',
    momento: 'modifica',
    tasti: ['Mod+D'],
    descrizione: 'Duplica',
    soundboard: 'duplica-suono',
  },
  {
    gruppo: 'soundboard',
    momento: 'modifica',
    tasti: ['Canc', 'Backspace'],
    descrizione: 'Elimina, con Annulla',
    soundboard: 'elimina-suono',
  },
  {
    gruppo: 'soundboard',
    momento: 'modifica',
    tasti: ['Mod+Z'],
    descrizione: 'Annulla',
    soundboard: 'annulla-modifica',
  },
  {
    gruppo: 'soundboard',
    momento: 'modifica',
    tasti: ['Mod+Maiusc+Z', 'Ctrl+Y'],
    descrizione: 'Ripristina',
    soundboard: 'ripristina-modifica',
  },

  // editor: onda e cursore
  { gruppo: 'editor-onda', tasti: ['Clic'], descrizione: 'Sposta il cursore' },
  {
    gruppo: 'editor-onda',
    tasti: ['Doppio clic'],
    descrizione: 'Sposta il cursore e suona da lì in adaptive (carica il brano e passa all\'adaptive, se serve)',
  },
  {
    gruppo: 'editor-onda',
    tasti: ['Spazio'],
    descrizione: 'Play / pausa del brano dell\'editor; se il lettore ne suona un altro, carica questo',
    comando: 'play-pausa',
  },
  { gruppo: 'editor-onda', tasti: ['Alt+←'], descrizione: 'Cursore alla battuta prima', comando: 'cursore-indietro' },
  { gruppo: 'editor-onda', tasti: ['Alt+→'], descrizione: 'Cursore alla battuta dopo', comando: 'cursore-avanti' },
  { gruppo: 'editor-onda', tasti: ['Alt+Maiusc+←'], descrizione: 'Cursore al battito prima', comando: 'battito-indietro' },
  { gruppo: 'editor-onda', tasti: ['Alt+Maiusc+→'], descrizione: 'Cursore al battito dopo', comando: 'battito-avanti' },
  { gruppo: 'editor-onda', tasti: ['Trascina'], descrizione: 'Il bordo in basso dell\'onda: la allarga o la stringe' },
  {
    gruppo: 'editor-onda',
    tasti: ['Mod+Rotella', 'Pizzica'],
    descrizione: "Zoom dell'onda attorno al puntatore (sul trackpad: pizzica con due dita)",
  },
  { gruppo: 'editor-onda', tasti: ['Clic destro'], descrizione: "Sull'onda: apre il menu delle azioni sul punto cliccato" },

  // editor: marcatori di tempo e griglia
  { gruppo: 'editor-marcatori', tasti: ['Clic'], descrizione: 'Su un rombo: sceglie il marcatore di tempo' },
  {
    gruppo: 'editor-marcatori',
    tasti: ['Canc', 'Backspace'],
    descrizione: 'Toglie il marcatore di tempo scelto (il primo resta)',
    comando: 'elimina-sezione',
  },
  {
    gruppo: 'editor-marcatori',
    tasti: ['T'],
    descrizione: 'Tap tempo: batti il tasto a tempo con la musica, poi «Usa» mette il BPM misurato nel marcatore scelto',
    comando: 'tap-tempo',
  },
  { gruppo: 'editor-marcatori', tasti: ['Alt+Clic'], descrizione: 'Su un rombo: toglie subito il marcatore di tempo' },
  { gruppo: 'editor-marcatori', tasti: ['Doppio clic'], descrizione: 'Su un rombo: toglie il marcatore di tempo' },
  { gruppo: 'editor-marcatori', tasti: ['Trascina'], descrizione: 'Il rombo di un marcatore: stira il tratto dal marcatore prima, le battute dopo tengono la durata' },
  { gruppo: 'editor-marcatori', tasti: ['Trascina'], descrizione: 'Una linea di battuta senza rombo: la sposta con tutte le successive' },
  { gruppo: 'editor-marcatori', tasti: ['Alt+Trascina'], descrizione: 'Una linea di battuta o un rombo: sposta solo quella' },
  { gruppo: 'editor-marcatori', tasti: ['Trascina'], descrizione: 'Lontano dalle linee di battuta: sposta tutta la griglia' },

  // editor: tratti e analisi
  { gruppo: 'editor-tratti', tasti: ['Trascina'], descrizione: 'Su un punto vuoto dell\'onda: seleziona un tratto, da analizzare da solo' },
  { gruppo: 'editor-tratti', tasti: ['Maiusc+Trascina'], descrizione: 'Come sopra, senza aggancio alle battute' },
  { gruppo: 'editor-tratti', tasti: ['Maiusc+Clic'], descrizione: 'Seleziona il tratto tra il cursore e il punto, da analizzare da solo' },
  { gruppo: 'editor-tratti', tasti: ['.'], descrizione: 'Cursore al punto da controllare dopo', comando: 'sospetto-dopo' },
  { gruppo: 'editor-tratti', tasti: [','], descrizione: 'Cursore al punto da controllare prima', comando: 'sospetto-prima' },

  // editor: sezioni
  { gruppo: 'editor-sezioni', tasti: ['N'], descrizione: 'Nuova sezione al cursore', comando: 'nuova-sezione' },
  {
    gruppo: 'editor-sezioni',
    tasti: ['Canc', 'Backspace'],
    descrizione: 'Elimina la sezione selezionata',
    comando: 'elimina-sezione',
  },
  {
    gruppo: 'editor-sezioni',
    tasti: ['Invio'],
    descrizione: 'Rinomina la sezione selezionata sull\'onda',
    comando: 'rinomina-sezione',
  },
  { gruppo: 'editor-sezioni', tasti: ['Doppio clic'], descrizione: "Sul segnaposto o sul nome di una sezione: suona dall'inizio della sezione" },
  { gruppo: 'editor-sezioni', tasti: ['Clic destro'], descrizione: 'Sul segnaposto o sul nome di una sezione: il menu con «Rinomina»' },
  { gruppo: 'editor-sezioni', tasti: ['Alt+↑'], descrizione: 'Seleziona la sezione prima', comando: 'sezione-prima' },
  { gruppo: 'editor-sezioni', tasti: ['Alt+↓'], descrizione: 'Seleziona la sezione dopo', comando: 'sezione-dopo' },
  { gruppo: 'editor-sezioni', tasti: ['Trascina'], descrizione: 'Il segnaposto di una sezione: ne sposta l\'inizio' },
  { gruppo: 'editor-sezioni', tasti: ['Maiusc+Trascina'], descrizione: 'Come sopra, senza aggancio alle battute' },

  // editor: annulla, ripeti e salva
  { gruppo: 'editor-modifica', tasti: ['Mod+Z'], descrizione: 'Annulla l\'ultima modifica', comando: 'annulla' },
  {
    gruppo: 'editor-modifica',
    tasti: ['Mod+Maiusc+Z', 'Ctrl+Y'],
    descrizione: 'Ripete la modifica annullata',
    comando: 'ripeti',
  },
  { gruppo: 'editor-modifica', tasti: ['Mod+S'], descrizione: 'Salva la scheda', comando: 'salva' },
]

export const sistemaDa = (userAgent: string): Sistema => (/Macintosh|Mac OS X/.test(userAgent) ? 'mac' : 'altro')

const CHIAVI: Record<string, string> = {
  Spazio: ' ',
  Canc: 'Delete',
  Backspace: 'Backspace',
  Invio: 'Enter',
  Esc: 'Escape',
  '↑': 'ArrowUp',
  '↓': 'ArrowDown',
  '←': 'ArrowLeft',
  '→': 'ArrowRight',
  Home: 'Home',
  Fine: 'End',
}

/** Il `KeyboardEvent.key` di un tasto dell'elenco (senza modificatori), o null se non è un tasto. */
export function chiaveDa(token: string): string | null {
  if (token in CHIAVI) return CHIAVI[token]
  return [...token].length === 1 ? token : null
}

/** Come si legge un tasto sul sistema in uso: Cmd/Ctrl, Option/Alt. */
export function etichettaTasto(token: string, sistema: Sistema): string {
  if (token === 'Mod') return sistema === 'mac' ? 'Cmd' : 'Ctrl'
  if (token === 'Alt') return sistema === 'mac' ? 'Option' : 'Alt'
  return token
}

/** Il primo modo di fare un'azione, scritto per il sistema: «Cmd+Z». */
export function tastiDi(id: IdScorciatoia, sistema: Sistema): string {
  const tasti = SCORCIATOIE.find((v) => v.comando === id || v.azione === id || v.soundboard === id || v.id === id)?.tasti ?? []
  const modo = tasti.find((c) => !c.split('+').some(eGesto)) ?? tasti[0] ?? ''
  return modo
    .split('+')
    .map((t) => etichettaTasto(t, sistema))
    .join('+')
}

/** Il sistema su cui gira l'app, per scrivere i tasti come li legge chi la usa. */
export const sistemaCorrente = (): Sistema => sistemaDa(navigator.userAgent)

/** Il testo di un tooltip col suo tasto, dall'elenco unico: «Salva la scheda (Cmd+S)». */
export function titoloConTasto(testo: string, id: IdScorciatoia, sistema: Sistema): string {
  const tasti = tastiDi(id, sistema)
  return tasti ? `${testo} (${tasti})` : testo
}

const NOME_FRECCE: Record<string, string> = { '↑': 'freccia su', '↓': 'freccia giù', '←': 'freccia sinistra', '→': 'freccia destra' }

const semplifica = (testo: string) =>
  testo
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase()

/** Le voci che contengono tutte le parole cercate: nella descrizione, nel gruppo o nei tasti. */
export function filtraScorciatoie(voci: VoceScorciatoia[], testo: string, sistema: Sistema): VoceScorciatoia[] {
  const parole = semplifica(testo).split(/\s+/).filter(Boolean)
  if (parole.length === 0) return voci
  return voci.filter((v) => {
    const gruppo = GRUPPI_SCORCIATOIE.find((g) => g.id === v.gruppo)?.titolo ?? ''
    const tasti = v.tasti.map((c) =>
      c
        .split('+')
        .map((t) => `${etichettaTasto(t, sistema)}${NOME_FRECCE[t] ? ` ${NOME_FRECCE[t]}` : ''}`)
        .join('+'),
    )
    const pagliaio = semplifica([v.descrizione, gruppo, ...tasti].join(' '))
    return parole.every((p) => pagliaio.includes(p))
  })
}
