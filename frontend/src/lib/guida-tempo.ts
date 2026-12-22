/** Guida rapida al tempo (T6): una ricetta, una riga, per ogni cosa che si fa col tempo nell'editor.
 * I nomi dei pulsanti sono quelli dell'interfaccia; i tasti vengono dall'elenco unico (scorciatoie.ts). */

import { tastiDi, type Sistema } from './scorciatoie'

/** Un pezzo di una ricetta: testo, o un tasto da mostrare come tasto. */
export type Parte = string | { tasto: string }

export type Ricetta = { id: string; titolo: string; parti: Parte[] }

export function ricetteTempo(sistema: Sistema): Ricetta[] {
  const tasto = (id: Parameters<typeof tastiDi>[0]): Parte => ({ tasto: tastiDi(id, sistema) })
  return [
    {
      id: 'netto',
      titolo: 'Cambio di tempo netto',
      parti: ['Nuovo marcatore dove cambia, poi scrivi il suo BPM con «graduale» spento: da quella battuta il tempo è un altro, di colpo.'],
    },
    {
      id: 'rampa',
      titolo: 'Accelerando o rallentando',
      parti: ['Trascina sull\'onda un tratto, scrivi il «BPM di arrivo» e premi «Rampa»: il tempo cambia per gradi lungo il tratto.'],
    },
    {
      id: 'graduale',
      titolo: 'Graduale fino al marcatore dopo',
      parti: ['Sul marcatore spunta «graduale»: il tempo va per gradi dal suo BPM a quello del marcatore dopo.'],
    },
    {
      id: 'metro',
      titolo: 'Cambio di metro',
      parti: ['Marcatore sulla battuta del cambio, poi cambia «/ battuta»: da lì le battute hanno quel numero di battiti.'],
    },
    {
      id: 'stira',
      titolo: 'Stirare un tratto',
      parti: ['Trascina il rombo di un marcatore: il tratto prima si allunga o si accorcia, le battute dopo tengono la durata.'],
    },
    {
      id: 'bpm-tratto',
      titolo: 'BPM da un tratto',
      parti: ['Seleziona un tratto che va da un «uno» a un altro, scrivi quante battute contiene e premi «BPM dal tratto».'],
    },
    {
      id: 'tap',
      titolo: 'Tap tempo',
      parti: ['Batti ', tasto('tap-tempo'), ' a tempo con la musica: dal quarto tocco c\'è il BPM, e «Usa» lo mette nel marcatore scelto.'],
    },
    {
      id: 'doppio-meta',
      titolo: 'Tempo doppio o metà',
      parti: ['L\'analisi ha preso i battiti a metà o a doppia velocità? «×2» e «÷2» cambiano le battute, non i battiti.'],
    },
    {
      id: 'uno',
      titolo: 'Spostare l\'uno',
      parti: ['Metti il cursore sul battito che è davvero l\'uno e premi «L\'uno è qui»: la griglia si allinea.'],
    },
    {
      id: 'menu',
      titolo: 'Menu del tasto destro',
      parti: [
        'Clic destro sull\'onda: marcatore, «L\'uno è qui», sezione; nel tratto anche «BPM dal tratto» e «Rampa…»; su un rombo «Togli marcatore» (',
        tasto('elimina-sezione'),
        ').',
      ],
    },
  ]
}

/** La ricetta come testo semplice, senza distinguere i tasti. */
export const testoRicetta = (r: Ricetta): string => r.parti.map((p) => (typeof p === 'string' ? p : p.tasto)).join('')
