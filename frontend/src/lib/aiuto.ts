/** Aiuto dell'editor della scheda (Q15): la riga in fondo che cambia con ciò che il mouse punta,
 * Le zone sono marcate con `data-aiuto` nell'interfaccia. L'elenco completo delle scorciatoie sta
 * in scorciatoie.ts (pagina Impostazioni): qui si citano i tasti da lì, con quelli del sistema in uso. */

import { etichettaTasto, tastiDi, type Sistema } from './scorciatoie'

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
  'play',
  'guida-tempo',
] as const

export type ZonaAiuto = (typeof ZONE_AIUTO)[number]

/** `{Alt}` si legge Option su Mac: la scrive `fraseAiuto`, col nome dei tasti di scorciatoie.ts. */
const FRASI: Record<Exclude<ZonaAiuto, 'registro'>, string> = {
  onda: 'Clic: cursore · doppio clic: suona da lì in adaptive · Spazio: play o pausa · trascina o Maiuscolo+clic: seleziona un tratto dal cursore · N: nuova sezione al cursore · frecce: battuta prima o dopo',
  segnaposto: 'Trascina per spostare l\'inizio (Maiuscolo: senza aggancio) · doppio clic: suona da qui · Invio o tasto destro: rinomina · Canc: elimina',
  fine: 'Trascina la fine del brano: la coda dopo diventa la sezione END',
  'maniglia-pre': 'Trascina l\'inizio della pre-sezione: si sente solo entrando nella sezione da un\'altra',
  'striscia-battute': 'Trascina una linea di battuta per spostarla con le successive ({Alt}: solo lei); lontano dalle linee sposti tutta la griglia · clic su un rombo: scegli il marcatore · Canc: toglie quello scelto · {Alt}+clic o doppio clic sul rombo: toglilo subito',
  griglia: 'Primo «uno»; le frecce spostano la griglia di un movimento o di una battuta · ×2 e ÷2: tempo doppio o metà, stessi battiti · Azzera griglia: tiene solo il primo marcatore e riparte da 0 s',
  tratto: 'Inizio e fine del tratto si scrivono in secondi · Analizza questo tratto: i marcatori cambiano solo qui · BPM dal tratto: inizio e fine sono due «uno», con le battute in mezzo · tasti punto (.) e virgola (,): punto da controllare dopo o prima',
  marcatore: 'Tempo e battiti dalla battuta del marcatore · graduale: il tempo va per gradi fino al marcatore dopo · + Marcatore: uno nuovo sulla battuta del cursore',
  lista: 'Clic su una riga per sceglierla · Analizza la sezione: il tempo cambia solo tra il suo inizio e quello della successiva · {Alt}+frecce su/giù: sezione prima o dopo · Canc: elimina la sezione scelta',
  'guida-tempo': 'Ricette per il tempo: cambio netto, accelerando e rallentando (rampa, graduale), cambio di metro, stirare, BPM dal tratto, tap tempo, ×2 e ÷2, l\'uno, menu del tasto destro',
  play: 'Play o pausa del brano di questa scheda (Spazio) · se il lettore suona un altro brano, lo sostituisce con questo · doppio clic sull\'onda: suona da quel punto in adaptive',
}

export function fraseAiuto(zona: ZonaAiuto | null, sistema: Sistema = 'altro'): string {
  if (zona === 'registro') {
    return `Clic su una riga per tornare a quel punto; ${tastiDi('annulla', sistema)} e ${tastiDi('ripeti', sistema)} vanno un passo alla volta`
  }
  if (zona) return FRASI[zona].replaceAll('{Alt}', etichettaTasto('Alt', sistema))
  return `${tastiDi('annulla', sistema)} annulla · ${tastiDi('salva', sistema)} salva · ${tastiDi('aiuto', sistema)} mostra tutte le scorciatoie · ${tastiDi('cerca', sistema)} cerca nella libreria · guida al tempo: il pulsante accanto al registro`
}

export function zonaAiuto(valore: string | undefined): ZonaAiuto | null {
  return (ZONE_AIUTO as readonly string[]).includes(valore ?? '') ? (valore as ZonaAiuto) : null
}
