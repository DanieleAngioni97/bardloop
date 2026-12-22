/** I tasti della pagina soundboard: dal tasto premuto all'azione, senza eseguirla (la esegue la pagina), e
 * le righe del pannello dei tasti. I tasti stanno nell'elenco unico (scorciatoie.ts): un test confronta le
 * voci con il gestore. I tasti dei riquadri ed Esc restano a soundboard.tsx, che li prende ovunque. */

import type { Direzione } from './modifica-soundboard'
import { eGesto, etichettaTasto, SCORCIATOIE, type Sistema } from './scorciatoie'
import { TASTI_RIQUADRI } from './soundboard'

export const AZIONI_SOUNDBOARD = [
  'passa-momento',
  'apri-tasti',
  'annulla-modifica',
  'ripristina-modifica',
  'duplica-suono',
  'rinomina-suono',
  'elimina-suono',
  'seleziona-suono',
  'sposta-suono',
] as const

export type AzioneSoundboard = (typeof AZIONI_SOUNDBOARD)[number]

/** Un tasto premuto: i campi di `KeyboardEvent` che servono, così il gestore si prova senza il DOM. */
export type TastoPremuto = { key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; shiftKey: boolean }

export type ContestoTasti = {
  momento: 'suona' | 'modifica'
  /** Il suono scelto in Modifica, se c'è */
  selezionato: string | null
  /** Il fuoco è in un campo di testo: i tasti sono suoi */
  scrivendo: boolean
  /** C'è un pannello, la ricerca o un dialogo aperti sopra la griglia */
  stratoAperto: boolean
  /** Il fuoco è su un pulsante, che con Invio fa il suo clic */
  fuocoSuPulsante: boolean
}

export type AzioneTasto = {
  azione: AzioneSoundboard
  /** Per `seleziona-suono` e `sposta-suono` */
  direzione?: Direzione
  /** Il suono selezionato, per le azioni che agiscono su di lui */
  suono?: string
}

const FRECCE: Record<string, Direzione> = { ArrowLeft: 'sinistra', ArrowRight: 'destra', ArrowUp: 'su', ArrowDown: 'giu' }

/**
 * L'azione di un tasto sulla pagina soundboard, o null se non è un suo tasto. Mod+E, annulla e ripristina
 * valgono in Suona e in Modifica; il resto solo in Modifica, e non con un pannello aperto. Scrivendo in un
 * campo restano al campo tutti, tranne Mod+E. Mod+C, V, A ed F5 sono del sistema e non si toccano; Mod+R è la ripetizione del lettore.
 */
export function gestoreTastiSoundboard(e: TastoPremuto, c: ContestoTasti): AzioneTasto | null {
  const mod = e.metaKey || e.ctrlKey
  const k = e.key.toLowerCase()
  if (mod && !e.altKey && !e.shiftKey && k === 'e') return { azione: 'passa-momento' }
  if (c.scrivendo) return null
  if (mod && !e.altKey) {
    if (k === 'z') return { azione: e.shiftKey ? 'ripristina-modifica' : 'annulla-modifica' }
    if (k === 'y' && e.ctrlKey && !e.metaKey && !e.shiftKey) return { azione: 'ripristina-modifica' }
  }
  if (!mod && !e.altKey && e.key === '?') return { azione: 'apri-tasti' }
  if (c.stratoAperto || c.momento !== 'modifica') return null

  const suono = c.selezionato
  if (mod) return k === 'd' && !e.altKey && !e.shiftKey && suono ? { azione: 'duplica-suono', suono } : null
  if (e.altKey) {
    const direzione = FRECCE[e.key]
    if (!direzione) return null
    if (!e.shiftKey) return { azione: 'seleziona-suono', direzione }
    return suono ? { azione: 'sposta-suono', direzione, suono } : null
  }
  if (!suono) return null
  if (e.key === 'Delete' || e.key === 'Backspace') return { azione: 'elimina-suono', suono }
  if (e.key === 'Enter' && !c.fuocoSuPulsante) return { azione: 'rinomina-suono', suono }
  return null
}

/** I tasti di una combinazione come si leggono sul sistema: `Mod` è ⌘ sul Mac e Ctrl altrove, `Alt` è Option sul Mac. */
export function etichetteTasto(combinazione: string, sistema: Sistema): string[] {
  return combinazione.split('+').map((t) => (t === 'Mod' && sistema === 'mac' ? '⌘' : etichettaTasto(t, sistema)))
}

const primoTasto = (tasti: string[]) => tasti.find((c) => !c.split('+').some(eGesto))

/** Il tasto di un'azione come si scrive in un menu, dall'elenco unico: «⌘D» sul Mac, «Ctrl+D» altrove. */
export function scritturaBreve(id: AzioneSoundboard, sistema: Sistema): string {
  const tasto = primoTasto(SCORCIATOIE.find((v) => v.soundboard === id)?.tasti ?? [])
  if (!tasto) return ''
  const [primo, ...resto] = etichetteTasto(tasto, sistema)
  return primo === '⌘' ? `⌘${resto.join('+')}` : [primo, ...resto].join('+')
}

/** Un modo di fare una cosa: tasti da mostrare come tasti, poi un gesto in lettere («Alt» + «trascina»), o un intervallo di tasti. */
export type Modo = { tasti: string[]; testo?: string; fino?: string }
export type RigaPannello = { modi: Modo[]; descrizione: string }
export type SezionePannello = { id: 'ovunque' | 'suona' | 'modifica'; titolo: string; nota?: string; righe: RigaPannello[] }

const SEZIONI: Omit<SezionePannello, 'righe'>[] = [
  { id: 'ovunque', titolo: 'Ovunque' },
  { id: 'suona', titolo: 'In Suona', nota: 'il clic lancia' },
  { id: 'modifica', titolo: 'In Modifica', nota: 'niente suona' },
]

const FRECCE_TASTI = ['←', '↑', '→', '↓']

/** I modi di una voce per il pannello; le quattro frecce con gli stessi modificatori diventano un tasto solo. */
function modiDa(tasti: string[], sistema: Sistema): Modo[] {
  const modi: Modo[] = []
  const gruppiFrecce = new Map<string, Modo>()
  for (const alternativa of tasti) {
    // Ctrl+Y è il modo di Windows e Linux: sul Mac si usa Cmd+Maiusc+Z
    if (sistema === 'mac' && alternativa.startsWith('Ctrl+')) continue
    if (alternativa === 'Tasto del riquadro') {
      modi.push({ tasti: [TASTI_RIQUADRI[0].toUpperCase()], fino: TASTI_RIQUADRI[TASTI_RIQUADRI.length - 1].toUpperCase() })
      continue
    }
    const pezzi = alternativa.split('+')
    const ultimo = pezzi[pezzi.length - 1]
    if (eGesto(ultimo)) {
      const davanti = pezzi.slice(0, -1)
      modi.push(davanti.length ? { tasti: etichetteTasto(davanti.join('+'), sistema), testo: ultimo.toLowerCase() } : { tasti: [], testo: ultimo })
      continue
    }
    if (FRECCE_TASTI.includes(ultimo)) {
      const prefisso = pezzi.slice(0, -1).join('+')
      const gruppo = gruppiFrecce.get(prefisso)
      if (gruppo) {
        gruppo.tasti[gruppo.tasti.length - 1] += ` ${ultimo}`
      } else {
        const nuovo: Modo = { tasti: [...(prefisso ? etichetteTasto(prefisso, sistema) : []), ultimo] }
        gruppiFrecce.set(prefisso, nuovo)
        modi.push(nuovo)
      }
      continue
    }
    modi.push({ tasti: etichetteTasto(alternativa, sistema) })
  }
  return modi
}

/** Le righe del pannello dei tasti, in tre sezioni, dalle voci della soundboard dell'elenco unico. */
export function righePannelloTasti(sistema: Sistema): SezionePannello[] {
  return SEZIONI.map((sezione) => ({
    ...sezione,
    righe: SCORCIATOIE.filter((v) => v.gruppo === 'soundboard' && v.momento === sezione.id).map((v) => ({
      modi: modiDa(v.tasti, sistema),
      descrizione: v.descrizione,
    })),
  }))
}
