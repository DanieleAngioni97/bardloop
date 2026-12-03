/** Aiuto dell'editor della scheda (Q15): la riga in fondo che cambia con ciò che il mouse punta,
 * e il pannello «?» con le scorciatoie. Le zone sono marcate con `data-aiuto` nell'interfaccia. */

import { ELENCO_SCORCIATOIE, type VoceScorciatoia } from './shortcuts'

export const ZONE_AIUTO = [
  'onda',
  'segnaposto',
  'fine',
  'maniglia-pre',
  'striscia-battute',
  'griglia',
  'marcatore',
  'tratto',
  'lista',
  'registro',
] as const

export type ZonaAiuto = (typeof ZONE_AIUTO)[number]

const FRASI: Record<ZonaAiuto, string> = {
  onda: 'Clic: cursore · doppio clic: anche la testina · N: nuova sezione al cursore · frecce: battuta prima o dopo',
  segnaposto: 'Trascina per spostare l\'inizio (Maiuscolo: senza aggancio) · Invio o doppio clic sul nome: rinomina · Canc: elimina',
  fine: 'Trascina la fine del brano: la coda dopo diventa la sezione END',
  'maniglia-pre': 'Trascina l\'inizio della pre-sezione: si sente solo entrando nella sezione da un\'altra',
  'striscia-battute': 'Trascina una linea di battuta per spostarla con le successive (Alt: solo lei); lontano dalle linee sposti tutta la griglia · clic su un rombo: scegli il marcatore · doppio clic: toglilo',
  griglia: 'Primo «uno»; le frecce spostano la griglia di un movimento o di una battuta · ×2 e ÷2: tempo doppio o metà, stessi battiti',
  tratto: 'Analizza questo tratto: i marcatori cambiano solo qui · BPM dal tratto: inizio e fine sono due «uno», con le battute in mezzo · tasti punto (.) e virgola (,): punto da controllare dopo o prima',
  marcatore: 'Tempo e battiti dalla battuta del marcatore · graduale: il tempo va per gradi fino al marcatore dopo · + Marcatore: uno nuovo sulla battuta del cursore',
  lista: 'Clic su una riga per sceglierla · Alt+frecce su/giù: sezione prima o dopo · Canc: elimina la sezione scelta',
  registro: 'Clic su una riga per tornare a quel punto; Cmd/Ctrl+Z e Maiuscolo+Cmd/Ctrl+Z vanno un passo alla volta',
}

export function fraseAiuto(zona: ZonaAiuto | null): string {
  return zona ? FRASI[zona] : 'Cmd/Ctrl+Z annulla · Cmd/Ctrl+S salva · ? mostra tutte le scorciatoie'
}

export function zonaAiuto(valore: string | undefined): ZonaAiuto | null {
  return (ZONE_AIUTO as readonly string[]).includes(valore ?? '') ? (valore as ZonaAiuto) : null
}

const DELL_EDITOR = ELENCO_SCORCIATOIE.filter((s) => s.dove === 'Editor della scheda')

/** Prima i comandi dell'editor, poi quelli del lettore ancora validi: un tasto che l'editor
 * usa per sé (N) non compare due volte con due significati. */
export const SCORCIATOIE_EDITOR: VoceScorciatoia[] = [
  ...DELL_EDITOR,
  ...ELENCO_SCORCIATOIE.filter((s) => s.dove === 'Ovunque' && !DELL_EDITOR.some((e) => e.comando === s.comando)),
]
