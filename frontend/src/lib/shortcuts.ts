import { chiaveDa, SCORCIATOIE } from './scorciatoie'

export const AZIONI_LETTORE = [
  'play-pausa',
  'muto',
  'volume-su',
  'volume-giu',
  'sezione-successiva',
  'sezione-precedente',
  'sezione-successiva-fine',
  'sezione-precedente-fine',
  'sezione-successiva-subito',
  'sezione-precedente-subito',
  'brano-successivo',
  'brano-precedente',
  'salto-avanti',
  'salto-indietro',
  'cerca',
  'ripetizione',
  'shuffle',
  'sezioni-elenchi',
] as const

/** Di quanto saltano Maiusc+→ e Maiusc+← fuori dall'adaptive, come su Spotify. */
export const PASSO_SALTO_S = 5

/** Dove va la testina dopo un salto di `passo` secondi (negativo: indietro), senza uscire dal brano. */
export function posizioneDopoSalto(posizione: number, passo: number, durata: number): number {
  return Math.min(Math.max(posizione + passo, 0), durata)
}

export type Scorciatoia = (typeof AZIONI_LETTORE)[number]

export type Tasto = {
  key: string
  scrivendo: boolean
  ctrl: boolean
  meta: boolean
  alt: boolean
  shift?: boolean
  /** Il brano che suona è in adaptive: assente vale sì. Fuori dall'adaptive Maiusc+frecce saltano di 5 s. */
  adaptive?: boolean
}

/**
 * I tasti del lettore, ricavati dall'elenco unico (scorciatoie.ts). La chiave è il tasto in minuscolo,
 * preceduto da `mod+` e/o `maiusc+`; le voci valide solo fuori dall'adaptive (`adaptive: false`) stanno
 * sotto `fuori+`. Alt e Ctrl espliciti non sono tasti del lettore.
 */
const TASTI: Record<string, Scorciatoia> = Object.fromEntries(
  SCORCIATOIE.flatMap((v) => {
    const azione = v.azione
    if (!azione) return []
    return v.tasti.flatMap((combinazione) => {
      const pezzi = combinazione.split('+')
      const chiave = chiaveDa(pezzi[pezzi.length - 1])
      const modificatori = pezzi.slice(0, -1)
      if (!chiave || modificatori.some((m) => m !== 'Mod' && m !== 'Maiusc')) return []
      const prefissi = [
        v.adaptive === false ? 'fuori' : '',
        modificatori.includes('Mod') ? 'mod' : '',
        modificatori.includes('Maiusc') ? 'maiusc' : '',
      ].filter(Boolean)
      return [[[...prefissi, chiave.toLowerCase()].join('+'), azione]]
    })
  }),
)

const INPUT_DI_TESTO = new Set(['text', 'search', 'number', 'email', 'password', 'url', 'tel', ''])

/** Si sta scrivendo solo in un campo di testo: pulsanti, caselle e barre lasciano le scorciatoie. */
export function staScrivendo(elemento: { tag: string; type: string; editable: boolean }): boolean {
  if (elemento.editable || elemento.tag === 'TEXTAREA') return true
  return elemento.tag === 'INPUT' && INPUT_DI_TESTO.has(elemento.type)
}

const TASTI_DEL_RADIO = new Set(['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', ' '])

/**
 * Un radio a fuoco si muove con le frecce e si sceglie con Spazio (così fa il browser): quei tasti sono
 * suoi, non del lettore né dell'editor. Vale per i veri `input[type=radio]` (icone e colori della
 * soundboard); i pulsanti con `role="radio"` non hanno frecce proprie e restano coi tasti dell'app.
 */
export function tastoDelRadio(elemento: { tag: string; type: string }, key: string): boolean {
  return elemento.tag === 'INPUT' && elemento.type === 'radio' && TASTI_DEL_RADIO.has(key)
}

/** L'azione di un tasto, o null se si sta scrivendo o non è una scorciatoia (R2.4). */
export function shortcutFor(tasto: Tasto): Scorciatoia | null {
  if (tasto.alt || tasto.scrivendo) return null
  const k = tasto.key.toLowerCase()
  if (tasto.ctrl || tasto.meta) {
    // Mod è Cmd su Mac e Ctrl altrove; i due insieme non sono un tasto del lettore
    if (tasto.ctrl && tasto.meta) return null
    return TASTI[`mod+${tasto.shift ? 'maiusc+' : ''}${k}`] ?? null
  }
  // Maiuscolo cambia l'azione di alcuni tasti (le frecce di lato); per gli altri vale il tasto da solo
  if (tasto.shift) {
    const fuori = tasto.adaptive === false ? TASTI[`fuori+maiusc+${k}`] : undefined
    return fuori ?? TASTI[`maiusc+${k}`] ?? TASTI[k] ?? null
  }
  return TASTI[k] ?? null
}

export const COMANDI_EDITOR = [
  'annulla',
  'ripeti',
  'salva',
  'elimina-sezione',
  'rinomina-sezione',
  'nuova-sezione',
  'sezione-prima',
  'sezione-dopo',
  'cursore-indietro',
  'cursore-avanti',
  'battito-indietro',
  'battito-avanti',
  'sospetto-prima',
  'sospetto-dopo',
  'aiuto',
  'play-pausa',
  'tap-tempo',
] as const

export type ComandoEditor = (typeof COMANDI_EDITOR)[number]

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
  // anche con Maiuscolo, come per il lettore: altrimenti lì suonerebbe il brano sbagliato
  if (tasto.key === ' ') return 'play-pausa'
  if (tasto.shift) return null
  if (k === 't') return 'tap-tempo'
  if (tasto.key === 'Delete' || tasto.key === 'Backspace') return 'elimina-sezione'
  if (tasto.key === 'Enter') return 'rinomina-sezione'
  if (k === 'n') return 'nuova-sezione'
  if (tasto.key === '.') return 'sospetto-dopo'
  if (tasto.key === ',') return 'sospetto-prima'
  return null
}
