import {
  aggancia,
  aggiungiSezione,
  battuteNelTratto,
  etichettaTolto,
  marcatoreRimovibile,
  senzaMarcatore,
  type Scheda,
} from './editor'
import type { IdScorciatoia } from './scorciatoie'
import type { ContestoVoceExtra } from './estensioni'
import { aggiungiMarcatore, battutaPiuVicina, daDueBattute, formatBattute, formatMinutiSecondi, unoQui } from './tempo'

export type IdVoceMenuOnda =
  | 'ascolta'
  | 'marcatore'
  | 'uno'
  | 'sezione'
  | 'bpm-tratto'
  | 'rampa'
  | 'analizza-tratto'
  | 'togli-marcatore'
  | 'rinomina-sezione'

export type VoceMenuOnda = {
  id: IdVoceMenuOnda
  etichetta: string
  /** Una nota accanto all'etichetta: dove agisce la voce */
  dettaglio?: string
  attiva: boolean
  /** Perché la voce non si può usare, se non si può */
  motivo?: string
  /** La scorciatoia che fa lo stesso, da mostrare accanto alla voce (i tasti vengono da scorciatoie.ts) */
  scorciatoia?: IdScorciatoia
  /** Le voci di gruppi diversi si separano con una linea */
  gruppo: number
}

export type ContestoMenuOnda = {
  /** Il punto cliccato, in secondi */
  t: number
  scheda: Scheda
  agganciaAttivo: boolean
  tratto: { da: number; a: number } | null
  /** La battuta del marcatore di tempo sotto il clic, se il clic è su un rombo */
  rombo: number | null
  /** L'indice della sezione il cui segnaposto sta sotto il clic, se il clic è su un segnaposto */
  sezione: number | null
  /** Il brano dell'editor si sta caricando nel lettore */
  caricamento: boolean
  /** Un'analisi o un salvataggio è in corso */
  occupato: boolean
  /** Il numero scritto nel campo «battute» del tratto, se l'utente l'ha cambiato */
  battuteTratto: number | null
}

export type EsitoVoceMenuOnda = {
  scheda: Scheda
  etichetta: string
  /** La sezione nuova, da selezionare */
  selezionaSezione?: number
  /** Il marcatore nuovo, da scegliere */
  scegliMarcatore?: number
}

const SENZA_GRIGLIA = 'Accendi la griglia per usarla'

/** L'istante dove agiscono «Ascolta» e «Nuova sezione»: il clic, agganciato alla battuta se l'aggancio è acceso. */
export const puntoDelMenu = (c: ContestoMenuOnda): number => aggancia(c.t, c.scheda.griglia, c.agganciaAttivo)

const dentro = (t: number, tratto: { da: number; a: number } | null) => tratto !== null && t >= tratto.da && t <= tratto.a

/**
 * Le voci del menu del tasto destro sull'onda, dal punto cliccato. Le voci che non c'entrano
 * (il tratto fuori dal tratto, «Togli» fuori da un rombo) non ci sono; quelle che adesso non
 * si possono usare restano spente, con il motivo.
 */
export function vociMenuOnda(c: ContestoMenuOnda): VoceMenuOnda[] {
  const g = c.scheda.griglia
  const punto = puntoDelMenu(c)
  const voci: VoceMenuOnda[] = []

  voci.push({
    id: 'ascolta',
    etichetta: 'Ascolta da qui',
    dettaglio: g ? `battuta ${formatBattute(punto, g)}` : formatMinutiSecondi(punto),
    attiva: !c.caricamento,
    motivo: c.caricamento ? 'Il brano si sta caricando nel lettore' : undefined,
    gruppo: 0,
  })

  const n = g ? battutaPiuVicina(g, c.t) : null
  const motivoMarcatore =
    g === null || n === null
      ? SENZA_GRIGLIA
      : n <= 0
        ? "Alla battuta 0 c'è già il primo marcatore di tempo"
        : g.marcatori.some((m) => m.battuta === n)
          ? `Sulla battuta ${n} c'è già un marcatore di tempo`
          : undefined
  voci.push({
    id: 'marcatore',
    etichetta: 'Nuovo marcatore di tempo qui',
    dettaglio: n !== null && n > 0 ? `battuta ${n}` : undefined,
    attiva: motivoMarcatore === undefined,
    motivo: motivoMarcatore,
    gruppo: 1,
  })
  voci.push({
    id: 'uno',
    etichetta: "L'uno è qui",
    attiva: g !== null,
    motivo: g ? undefined : SENZA_GRIGLIA,
    gruppo: 1,
  })
  const sezionePossibile = aggiungiSezione(c.scheda, punto) !== c.scheda
  voci.push({
    id: 'sezione',
    etichetta: 'Nuova sezione qui',
    attiva: sezionePossibile,
    motivo: sezionePossibile ? undefined : "Qui non può iniziare una sezione: è fuori dal brano o troppo vicino a un'altra",
    scorciatoia: 'nuova-sezione',
    gruppo: 1,
  })

  if (dentro(c.t, c.tratto)) {
    voci.push({ id: 'bpm-tratto', etichetta: 'BPM dal tratto', attiva: g !== null, motivo: g ? undefined : SENZA_GRIGLIA, gruppo: 2 })
    voci.push({ id: 'rampa', etichetta: 'Rampa…', attiva: g !== null, motivo: g ? undefined : SENZA_GRIGLIA, gruppo: 2 })
    const motivoAnalisi = g === null ? SENZA_GRIGLIA : c.occupato ? "Un'altra operazione è in corso" : undefined
    voci.push({
      id: 'analizza-tratto',
      etichetta: 'Analizza questo tratto',
      attiva: motivoAnalisi === undefined,
      motivo: motivoAnalisi,
      gruppo: 2,
    })
  }

  if (c.rombo !== null) {
    const rimovibile = marcatoreRimovibile(g, c.rombo)
    voci.push({
      id: 'togli-marcatore',
      etichetta: 'Togli marcatore',
      dettaglio: `battuta ${c.rombo}`,
      attiva: rimovibile,
      motivo: rimovibile ? undefined : "Il primo marcatore resta: dà il tempo dall'inizio",
      scorciatoia: 'elimina-sezione',
      gruppo: 3,
    })
  }

  const nome = c.sezione === null ? undefined : c.scheda.sezioni[c.sezione]?.nome
  if (nome !== undefined) {
    voci.push({ id: 'rinomina-sezione', etichetta: 'Rinomina', dettaglio: nome, attiva: true, scorciatoia: 'rinomina-sezione', gruppo: 4 })
  }
  return voci
}

/**
 * Cosa fa alla scheda una voce attiva; `null` se la voce non cambia la scheda (si ascolta, si apre
 * il pannello, si analizza, si rinomina) o in quel punto non si può usare.
 */
export function applicaVoceMenuOnda(id: IdVoceMenuOnda, c: ContestoMenuOnda): EsitoVoceMenuOnda | null {
  const { scheda } = c
  const g = scheda.griglia
  if (!vociMenuOnda(c).some((v) => v.id === id && v.attiva)) return null
  const punto = puntoDelMenu(c)
  if (id === 'sezione') {
    const nuova = aggiungiSezione(scheda, punto)
    return { scheda: nuova, etichetta: 'Nuova sezione', selezionaSezione: nuova.sezioni.findIndex((s) => s.inizio_s === punto) }
  }
  if (id === 'togli-marcatore' && c.rombo !== null) {
    return { scheda: senzaMarcatore(scheda, c.rombo), etichetta: etichettaTolto(c.rombo) }
  }
  if (!g) return null
  if (id === 'marcatore') {
    const n = battutaPiuVicina(g, c.t)
    return { scheda: { ...scheda, griglia: aggiungiMarcatore(g, n) }, etichetta: `Marcatore sulla battuta ${n}`, scegliMarcatore: n }
  }
  if (id === 'uno') return { scheda: { ...scheda, griglia: unoQui(g, c.t) }, etichetta: "L'uno è qui" }
  if (id === 'bpm-tratto' && c.tratto) {
    const n = c.battuteTratto ?? battuteNelTratto(g, c.tratto.da, c.tratto.a)
    return { scheda: { ...scheda, griglia: daDueBattute(g, c.tratto.da, c.tratto.a, n) }, etichetta: `BPM da ${n} battute` }
  }
  return null
}

/** Il contesto che le estensioni ricevono per le loro voci: dove è stato aperto il menu, senza i dettagli dell'editor. */
export function contestoEstensioni(
  c: ContestoMenuOnda,
  branoId: string,
  apriPannello: (id: string) => void,
): ContestoVoceExtra {
  const t = puntoDelMenu(c)
  const nome = c.sezione === null ? undefined : c.scheda.sezioni[c.sezione]?.nome
  return {
    branoId,
    t,
    tratto: dentro(c.t, c.tratto) ? c.tratto : null,
    sezione: c.sezione !== null && nome !== undefined ? { indice: c.sezione, nome } : null,
    apriPannello,
  }
}
