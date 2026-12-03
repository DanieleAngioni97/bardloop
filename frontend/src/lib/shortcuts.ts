export type Scorciatoia =
  | 'play-pausa'
  | 'muto'
  | 'volume-su'
  | 'volume-giu'
  | 'sezione-successiva'
  | 'sezione-precedente'
  | 'sezione-successiva-fine'
  | 'sezione-precedente-fine'
  | 'brano-successivo'

export type Tasto = {
  key: string
  scrivendo: boolean
  ctrl: boolean
  meta: boolean
  alt: boolean
  shift?: boolean
}

export type VoceScorciatoia = {
  /** Come si mostra in Impostazioni */
  comando: string
  descrizione: string
  dove: string
  /** Solo per i tasti: il valore di `KeyboardEvent.key` e l'azione che fa partire */
  tasto?: string
  azione?: Scorciatoia
}

/** Unica fonte dei comandi: i tasti attivi e l'elenco in Impostazioni nascono da qui. */
export const ELENCO_SCORCIATOIE: VoceScorciatoia[] = [
  { comando: 'Spazio', descrizione: 'Play / pausa', dove: 'Ovunque', tasto: ' ', azione: 'play-pausa' },
  { comando: 'M', descrizione: 'Muto sì / no', dove: 'Ovunque', tasto: 'm', azione: 'muto' },
  { comando: 'Freccia su', descrizione: 'Alza il volume', dove: 'Ovunque', tasto: 'ArrowUp', azione: 'volume-su' },
  { comando: 'Freccia giù', descrizione: 'Abbassa il volume', dove: 'Ovunque', tasto: 'ArrowDown', azione: 'volume-giu' },
  { comando: 'S', descrizione: 'Passa alla sezione successiva', dove: 'Ovunque', tasto: 's', azione: 'sezione-successiva' },
  { comando: 'N', descrizione: 'Passa al brano successivo', dove: 'Ovunque', tasto: 'n', azione: 'brano-successivo' },
  {
    comando: 'Freccia destra / sinistra',
    descrizione: 'Sezione dopo o prima, alla fine del giro di loop',
    dove: 'Lettore ed editor, brano adaptive',
  },
  {
    comando: 'Maiuscolo + freccia destra / sinistra',
    descrizione: 'Sezione dopo o prima, al prossimo giro di battute',
    dove: 'Lettore ed editor, brano adaptive',
  },
  { comando: 'Doppio clic', descrizione: 'Suona il brano', dove: 'Elenco dei brani' },
  { comando: 'Esc', descrizione: 'Chiude il menu del brano', dove: 'Elenco dei brani' },
  // la soundboard gestisce questi tasti da sé (soundboard.tsx): qui solo per l'elenco
  { comando: 'Tasto sul riquadro', descrizione: 'Suona il suono, o lo accende e spegne se è un loop', dove: 'Soundboard' },
  { comando: 'Esc', descrizione: 'Sfuma e ferma i suoni della soundboard, da qualunque pagina', dove: 'Soundboard' },
  { comando: 'Maiuscolo + Esc', descrizione: 'Ferma subito i suoni della soundboard, da qualunque pagina', dove: 'Soundboard' },
  { comando: 'Clic', descrizione: 'Sposta il cursore', dove: 'Editor della scheda' },
  {
    comando: 'Doppio clic',
    descrizione: 'Sposta il cursore; se il brano suona o è in pausa, anche la testina',
    dove: 'Editor della scheda',
  },
  { comando: 'Maiuscolo + trascina', descrizione: 'Sposta un segnaposto senza aggancio alle battute', dove: 'Editor della scheda' },
  { comando: 'Maiuscolo + clic', descrizione: 'Cursore senza aggancio alle battute', dove: 'Editor della scheda' },
  { comando: 'Cmd/Ctrl + Z', descrizione: 'Annulla l\'ultima modifica', dove: 'Editor della scheda' },
  { comando: 'Cmd/Ctrl + Maiuscolo + Z', descrizione: 'Ripete la modifica annullata', dove: 'Editor della scheda' },
  { comando: 'Cmd/Ctrl + S', descrizione: 'Salva la scheda', dove: 'Editor della scheda' },
  { comando: 'N', descrizione: 'Nuova sezione al cursore', dove: 'Editor della scheda' },
  { comando: 'Canc', descrizione: 'Elimina la sezione selezionata', dove: 'Editor della scheda' },
  { comando: 'Invio o doppio clic sul nome', descrizione: 'Rinomina la sezione selezionata sull\'onda', dove: 'Editor della scheda' },
  { comando: 'Alt + freccia su / giù', descrizione: 'Seleziona la sezione prima o dopo', dove: 'Editor della scheda' },
  { comando: 'Alt + freccia sinistra / destra', descrizione: 'Cursore alla battuta prima o dopo', dove: 'Editor della scheda' },
  { comando: 'Alt + Maiuscolo + freccia sinistra / destra', descrizione: 'Cursore al battito prima o dopo', dove: 'Editor della scheda' },
  { comando: 'Punto / virgola', descrizione: 'Cursore al punto sospetto dopo o prima', dove: 'Editor della scheda' },
  { comando: 'Trascina su un punto vuoto', descrizione: 'Seleziona un tratto, da analizzare da solo', dove: 'Editor della scheda' },
  { comando: '?', descrizione: 'Mostra o nasconde le scorciatoie dell\'editor', dove: 'Editor della scheda' },
]

const TASTI: Record<string, Scorciatoia> = Object.fromEntries(
  ELENCO_SCORCIATOIE.flatMap((s) => (s.tasto && s.azione ? [[s.tasto.toLowerCase(), s.azione]] : [])),
)

const INPUT_DI_TESTO = new Set(['text', 'search', 'number', 'email', 'password', 'url', 'tel', ''])

/** Si sta scrivendo solo in un campo di testo: pulsanti, caselle e barre lasciano le scorciatoie. */
export function staScrivendo(elemento: { tag: string; type: string; editable: boolean }): boolean {
  if (elemento.editable || elemento.tag === 'TEXTAREA') return true
  return elemento.tag === 'INPUT' && INPUT_DI_TESTO.has(elemento.type)
}

/** L'azione di un tasto, o null se si sta scrivendo o non è una scorciatoia (R2.4). */
export function shortcutFor(tasto: Tasto): Scorciatoia | null {
  if (tasto.ctrl || tasto.meta || tasto.alt || tasto.scrivendo) return null
  // le frecce di lato cambiano sezione: senza Maiuscolo a fine giro, con Maiuscolo al prossimo giro
  if (tasto.key === 'ArrowRight') return tasto.shift ? 'sezione-successiva' : 'sezione-successiva-fine'
  if (tasto.key === 'ArrowLeft') return tasto.shift ? 'sezione-precedente' : 'sezione-precedente-fine'
  return TASTI[tasto.key.toLowerCase()] ?? null
}

export type ComandoEditor =
  | 'annulla'
  | 'ripeti'
  | 'salva'
  | 'elimina-sezione'
  | 'rinomina-sezione'
  | 'nuova-sezione'
  | 'sezione-prima'
  | 'sezione-dopo'
  | 'cursore-indietro'
  | 'cursore-avanti'
  | 'battito-indietro'
  | 'battito-avanti'
  | 'sospetto-prima'
  | 'sospetto-dopo'
  | 'aiuto'

/** Il comando dell'editor della scheda per un tasto, o null. Annulla, ripeti e salva valgono
 * anche scrivendo in un campo: la cronologia della bozza vince su quella del campo. */
export function comandoEditor(tasto: Tasto & { shift: boolean }): ComandoEditor | null {
  const k = tasto.key.toLowerCase()
  if ((tasto.ctrl || tasto.meta) && !tasto.alt) {
    if (k === 'z') return tasto.shift ? 'ripeti' : 'annulla'
    if (k === 'y' && tasto.ctrl) return 'ripeti'
    if (k === 's' && !tasto.shift) return 'salva'
    return null
  }
  if (tasto.scrivendo || tasto.ctrl || tasto.meta) return null
  // con Alt: le frecce di lato muovono il cursore; senza, cambiano sezione come nel lettore
  if (tasto.alt) {
    if (tasto.key === 'ArrowUp') return 'sezione-prima'
    if (tasto.key === 'ArrowDown') return 'sezione-dopo'
    if (tasto.key === 'ArrowLeft') return tasto.shift ? 'battito-indietro' : 'cursore-indietro'
    if (tasto.key === 'ArrowRight') return tasto.shift ? 'battito-avanti' : 'cursore-avanti'
    return null
  }
  if (tasto.key === '?') return 'aiuto'
  if (tasto.shift) return null
  if (tasto.key === 'Delete' || tasto.key === 'Backspace') return 'elimina-sezione'
  if (tasto.key === 'Enter') return 'rinomina-sezione'
  if (k === 'n') return 'nuova-sezione'
  if (tasto.key === '.') return 'sospetto-dopo'
  if (tasto.key === ',') return 'sospetto-prima'
  return null
}
