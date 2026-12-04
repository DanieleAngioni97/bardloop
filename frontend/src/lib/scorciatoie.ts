/** Tutte le scorciatoie dell'app, in un posto solo: la pagina Impostazioni le mostra, i tasti
 * del lettore (shortcuts.ts) ne ricavano la tabella, e un test confronta ogni voce con i gestori
 * di tastiera veri (scorciatoie.test.ts), così l'elenco e il codice non divergono. */

import type { ComandoEditor, Scorciatoia } from './shortcuts'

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
  /** L'editor della scheda (comandoEditor): idem */
  comando?: ComandoEditor
}

const GESTI = ['Clic', 'Doppio clic', 'Clic destro', 'Trascina', 'Swipe a destra', 'Swipe a sinistra']

export const eGesto = (token: string) => GESTI.includes(token)

export const SCORCIATOIE: VoceScorciatoia[] = [
  // lettore
  { gruppo: 'riproduzione', tasti: ['Spazio'], descrizione: 'Play / pausa', azione: 'play-pausa' },
  { gruppo: 'riproduzione', tasti: ['M'], descrizione: 'Muto sì / no', azione: 'muto' },
  { gruppo: 'riproduzione', tasti: ['↑'], descrizione: 'Alza il volume', azione: 'volume-su' },
  { gruppo: 'riproduzione', tasti: ['↓'], descrizione: 'Abbassa il volume', azione: 'volume-giu' },
  {
    gruppo: 'riproduzione',
    tasti: ['N'],
    descrizione: 'Passa al brano successivo (nell\'editor della scheda N crea una sezione)',
    azione: 'brano-successivo',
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
  },
  {
    gruppo: 'riproduzione',
    tasti: ['Maiusc+←'],
    descrizione: 'Sezione prima, al prossimo giro di battute (brano adaptive)',
    azione: 'sezione-precedente',
  },

  // navigazione
  { gruppo: 'navigazione', tasti: ['Swipe a destra'], descrizione: 'Due dita sul trackpad verso destra: torna indietro' },
  { gruppo: 'navigazione', tasti: ['Swipe a sinistra'], descrizione: 'Due dita sul trackpad verso sinistra: va avanti' },
  { gruppo: 'navigazione', tasti: ['?'], descrizione: 'Nell\'editor della scheda: apre queste scorciatoie', comando: 'aiuto' },

  // elenchi e menu
  { gruppo: 'elenchi', tasti: ['Doppio clic'], descrizione: 'Su un brano dell\'elenco: lo suona' },
  { gruppo: 'elenchi', tasti: ['Clic destro'], descrizione: 'Su un brano, un album o una playlist: apre il menu delle azioni' },
  { gruppo: 'elenchi', tasti: ['Doppio clic'], descrizione: 'Sulla copertina del brano che suona, in basso: apre la sua scheda, o la crea' },
  { gruppo: 'elenchi', tasti: ['Esc'], descrizione: 'Chiude il menu o il pannello aperto; annulla una rinomina' },

  // soundboard (gestita da soundboard.tsx)
  {
    gruppo: 'soundboard',
    tasti: ['Tasto del riquadro'],
    descrizione: 'Suona il suono, o lo accende e spegne se è un loop',
  },
  { gruppo: 'soundboard', tasti: ['Esc'], descrizione: 'Sfuma e ferma i suoni della soundboard, da qualunque pagina' },
  { gruppo: 'soundboard', tasti: ['Maiusc+Esc'], descrizione: 'Ferma subito i suoni della soundboard, da qualunque pagina' },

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

  // editor: marcatori di tempo e griglia
  { gruppo: 'editor-marcatori', tasti: ['Clic'], descrizione: 'Su un rombo: sceglie il marcatore di tempo' },
  {
    gruppo: 'editor-marcatori',
    tasti: ['Canc', 'Backspace'],
    descrizione: 'Toglie il marcatore di tempo scelto (il primo resta)',
    comando: 'elimina-sezione',
  },
  { gruppo: 'editor-marcatori', tasti: ['Alt+Clic'], descrizione: 'Su un rombo: toglie subito il marcatore di tempo' },
  { gruppo: 'editor-marcatori', tasti: ['Doppio clic'], descrizione: 'Su un rombo: toglie il marcatore di tempo' },
  { gruppo: 'editor-marcatori', tasti: ['Trascina'], descrizione: 'Una linea di battuta: la sposta con tutte le successive' },
  { gruppo: 'editor-marcatori', tasti: ['Alt+Trascina'], descrizione: 'Una linea di battuta: sposta solo quella' },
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
  { gruppo: 'editor-sezioni', tasti: ['Doppio clic'], descrizione: 'Sul nome di una sezione: la rinomina' },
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

/** Il primo modo di fare un comando dell'editor, scritto per il sistema: «Cmd+Z». */
export function tastiDi(comando: ComandoEditor, sistema: Sistema): string {
  const modo = SCORCIATOIE.find((v) => v.comando === comando)?.tasti[0] ?? ''
  return modo
    .split('+')
    .map((t) => etichettaTasto(t, sistema))
    .join('+')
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
