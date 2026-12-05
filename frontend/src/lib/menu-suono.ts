import type { Sistema } from './scorciatoie'
import { NOME_TIPO, type Scena, type Suono, type TipoSuono } from './soundboard'
import { scritturaBreve, type AzioneSoundboard } from './tasti-soundboard'

export type IdVoceMenuSuono =
  | 'modifica'
  | 'rinomina'
  | 'duplica'
  | 'cambia-tasto'
  | 'sostituisci-file'
  | 'mostra-ispettore'
  | 'elimina'
  | 'passa-a-modifica'

export type IdSottomenuSuono = 'tipo' | 'sposta-in' | 'aggiungi-a-scena'

export type VoceMenuSuono =
  | { tipo: 'voce'; id: IdVoceMenuSuono; etichetta: string; tasto?: string; pericolo?: boolean }
  | {
      tipo: 'sotto'
      id: IdSottomenuSuono
      etichetta: string
      scelte: { id: string; etichetta: string; scelta: boolean }[]
      disabilitata?: boolean
    }
  | { tipo: 'linea' }

export type ContestoMenuSuono = {
  momento: 'suona' | 'modifica'
  suono: Suono
  gruppi: string[]
  scene: Scena[]
  sistema: Sistema
}

const TIPI: TipoSuono[] = ['loop', 'colpo', 'sparso']

const MARGINE = 8

const linea: VoceMenuSuono = { tipo: 'linea' }

/**
 * Le voci del menu di un suono (tasto destro su un riquadro). In Suona poche e rapide, che non cambiano il
 * momento: «Modifica…» apre l'Ispettore. In Modifica tutte le azioni dell'Ispettore, con il tasto che le fa
 * dall'elenco unico (tasti-soundboard.ts).
 */
export function vociMenuSuono({ momento, suono, gruppi, scene, sistema }: ContestoMenuSuono): VoceMenuSuono[] {
  const voce = (id: IdVoceMenuSuono, etichetta: string, azione?: AzioneSoundboard, pericolo?: boolean): VoceMenuSuono => {
    const tasto = azione ? scritturaBreve(azione, sistema) : ''
    return { tipo: 'voce', id, etichetta, ...(tasto && { tasto }), ...(pericolo && { pericolo }) }
  }
  if (momento === 'suona') {
    return [
      voce('modifica', 'Modifica…'),
      voce('rinomina', 'Rinomina'),
      linea,
      voce('passa-a-modifica', 'Passa a Modifica', 'passa-momento'),
    ]
  }
  return [
    voce('rinomina', 'Rinomina', 'rinomina-suono'),
    voce('duplica', 'Duplica', 'duplica-suono'),
    voce('cambia-tasto', 'Cambia tasto…'),
    voce('sostituisci-file', 'Sostituisci file…'),
    linea,
    {
      tipo: 'sotto',
      id: 'tipo',
      etichetta: 'Tipo',
      scelte: TIPI.map((t) => ({ id: t, etichetta: NOME_TIPO[t], scelta: suono.tipo === t })),
    },
    {
      tipo: 'sotto',
      id: 'sposta-in',
      etichetta: 'Sposta in',
      scelte: gruppi.map((g) => ({ id: g, etichetta: g, scelta: g === suono.gruppo })),
    },
    {
      tipo: 'sotto',
      id: 'aggiungi-a-scena',
      etichetta: 'Aggiungi alla scena',
      scelte: scene.map((c) => ({ id: c.id, etichetta: c.nome, scelta: suono.id in c.suoni })),
      ...(scene.length === 0 && { disabilitata: true }),
    },
    linea,
    voce('mostra-ispettore', "Mostra nell'Ispettore"),
    voce('elimina', 'Elimina', 'elimina-suono', true),
  ]
}

/** Da che parte della voce si apre il sottomenu: a destra, se ci sta; se no a sinistra, se ci sta. */
export function latoSottomenu(voce: { destra: number; sinistra: number }, larghezza: number, finestra: number): 'destra' | 'sinistra' {
  if (voce.destra + larghezza <= finestra - MARGINE) return 'destra'
  return voce.sinistra - larghezza >= MARGINE ? 'sinistra' : 'destra'
}

/** Di quanto spostare in verticale un sottomenu perché stia nella finestra: sale se esce dal fondo, mai oltre il bordo in alto. */
export function spostamentoSottomenu(alto: number, altezza: number, finestra: number): number {
  const spostamento = alto + altezza > finestra - MARGINE ? finestra - MARGINE - altezza - alto : 0
  return alto + spostamento < MARGINE ? MARGINE - alto : spostamento
}
